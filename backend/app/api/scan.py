from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.schemas.scan import (
    ScanHistoryRead,
    ScanRootCreate,
    ScanRootRead,
    ScanTriggerRequest,
)
from app.services.scan_service import (
    create_scan_root,
    list_history,
    list_scan_roots,
    trigger_scan,
)

router = APIRouter(prefix="/scan", tags=["Scan"])


@router.post(
    "/roots",
    response_model=ScanRootRead,
    status_code=status.HTTP_201_CREATED,
    summary="Register a scan root",
)
def add_scan_root(body: ScanRootCreate, db: Session = Depends(get_db)):
    """
    Register a directory for FOLM to monitor.
    Idempotent — returns the existing record if the path is already registered.
    """
    return create_scan_root(path=body.path, display_name=body.display_name, db=db)


@router.get(
    "/roots",
    response_model=list[ScanRootRead],
    summary="List all scan roots",
)
def get_scan_roots(db: Session = Depends(get_db)):
    """Return all registered scan roots."""
    return list_scan_roots(db=db)


@router.delete(
    "/roots/{root_id}",
    summary="Remove a registered scan root",
)
def remove_scan_root(root_id: str, db: Session = Depends(get_db)):
    """Remove a scan root and delete all its indexed folders and files."""
    import uuid
    from app.database.models.scan_root import ScanRoot
    from app.database.models.file import File
    from app.database.models.folder import Folder
    
    try:
        uid = uuid.UUID(root_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid UUID format")
        
    root = db.query(ScanRoot).filter(ScanRoot.id == uid).first()
    if not root:
        raise HTTPException(status_code=404, detail="Scan root not found")
        
    # Delete associated files cascadingly
    db.query(File).filter(File.folder_id.in_(
        db.query(Folder.id).filter(Folder.scan_root_id == uid)
    )).delete(synchronize_session=False)
    
    # Delete associated folders
    db.query(Folder).filter(Folder.scan_root_id == uid).delete(synchronize_session=False)
    
    # Delete the root itself
    db.delete(root)
    db.commit()
    return {"message": f"Successfully removed scan root: {root.path}"}



@router.post(
    "/trigger",
    response_model=ScanHistoryRead,
    summary="Trigger a filesystem scan",
)
def run_scan(body: ScanTriggerRequest, db: Session = Depends(get_db)):
    """
    Trigger a full filesystem scan on the given path.

    - Traverses the directory recursively
    - Collects metadata (size, hash, timestamps, mime type) for every file
    - Detects new, modified, and deleted files compared to the last scan
    - Returns scan statistics when complete

    Note: This call blocks until the scan is finished.
    """
    try:
        return trigger_scan(path=body.path, db=db)
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(exc),
        ) from exc


@router.get(
    "/history",
    response_model=list[ScanHistoryRead],
    summary="Get recent scan history",
)
def get_scan_history(limit: int = 20, db: Session = Depends(get_db)):
    """Return the most recent scan history entries across all scan roots."""
    return list_history(limit=limit, db=db)


# ── Full Sync Pipeline Orchestration ─────────────────────────────────────────
import datetime
import logging
from fastapi import BackgroundTasks
from app.services.extraction_service import trigger_extraction
from app.services.embed_pipeline_service import trigger_embedding

logger = logging.getLogger("FOLM-Sync")

sync_status = {
    "status": "idle",       # idle, scanning, extracting, embedding, completed, failed
    "message": "FOLM Core Active",
    "progress": 0,
    "last_sync": None
}

@router.get(
    "/sync/status",
    summary="Get full sync pipeline status",
)
def get_sync_status():
    """Return progress and current state of the filesystem sync pipeline."""
    return sync_status


def run_full_sync_pipeline(db_session_factory):
    global sync_status
    db = db_session_factory()
    try:
        # 1. Get all scan roots
        roots = list_scan_roots(db=db)
        if not roots:
            sync_status.update({
                "status": "completed",
                "message": "No folders registered. Please add a scan folder first!",
                "progress": 100
            })
            return

        # 2. Filesystem Scan
        sync_status.update({"status": "scanning", "message": "Scanning registered folders...", "progress": 15})
        for root in roots:
            logger.info(f"Sync: Scanning root {root.path}")
            trigger_scan(path=root.path, db=db)

        # 3. Extraction & Chunking
        sync_status.update({"status": "extracting", "message": "Extracting text and chunking files...", "progress": 50})
        trigger_extraction(db=db)

        # 4. Embedding generation
        sync_status.update({"status": "embedding", "message": "Generating embeddings and updating vector index...", "progress": 80})
        trigger_embedding(db=db)

        sync_status.update({
            "status": "completed",
            "message": "Sync completed successfully!",
            "progress": 100,
            "last_sync": datetime.datetime.now().isoformat()
        })
        logger.info("Sync: Full pipeline completed successfully!")

    except Exception as exc:
        logger.error(f"Sync failed: {exc}")
        sync_status.update({
            "status": "failed",
            "message": f"Sync failed: {str(exc)}",
            "progress": 0
        })
    finally:
        db.close()


@router.post(
    "/sync/trigger",
    summary="Trigger full sync pipeline",
)
def trigger_full_sync(background_tasks: BackgroundTasks, db: Session = Depends(get_db)):
    """
    Triggers a background task that sequentially runs directory scan,
    un-indexed file content extraction/chunking, and Qdrant vector embedding.
    """
    global sync_status
    if sync_status["status"] in ["scanning", "extracting", "embedding"]:
        raise HTTPException(status_code=400, detail="Sync is already in progress.")

    sync_status.update({
        "status": "started",
        "message": "Initializing laptop scan...",
        "progress": 5
    })

    from app.database.session import SessionLocal
    background_tasks.add_task(run_full_sync_pipeline, SessionLocal)
    return {"message": "Sync pipeline started."}


from app.services.query_tools import list_duplicates, get_unused_folders

@router.get("/duplicates", summary="Get list of duplicate files")
def get_duplicates(db: Session = Depends(get_db)):
    """Find and return list of duplicate files based on content hash."""
    return list_duplicates(db=db)


@router.get("/unused-folders", summary="Get list of unused folders")
def get_unused_folders_endpoint(days: int = 365, db: Session = Depends(get_db)):
    """Find and return list of folders that haven't been accessed for N days."""
    return get_unused_folders(days=days, db=db)


