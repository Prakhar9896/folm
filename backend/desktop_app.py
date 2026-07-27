import ctypes
from ctypes import wintypes
import os
import sys
import subprocess
import logging
import webbrowser

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
)
logger = logging.getLogger("FOLM-Desktop")


# ── Windows Startup Shortcut Registration ─────────────────────────────────────

def register_startup() -> None:
    """Create a Windows shortcut in the Startup folder to run the hotkey listener on boot."""
    try:
        startup_dir = os.path.expandvars(r'%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup')
        shortcut_path = os.path.join(startup_dir, 'FOLM.lnk')
        
        if os.path.exists(shortcut_path):
            logger.info("Startup shortcut already exists.")
            return

        target_script = os.path.abspath(__file__)
        python_w = sys.executable.replace("python.exe", "pythonw.exe") # run silently (no console window)
        
        ps_cmd = (
            f"$WshShell = New-Object -ComObject WScript.Shell; "
            f"$Shortcut = $WshShell.CreateShortcut('{shortcut_path}'); "
            f"$Shortcut.TargetPath = '{python_w}'; "
            f"$Shortcut.Arguments = '\"{target_script}\"'; "
            f"$Shortcut.WorkingDirectory = '{os.path.dirname(target_script)}'; "
            f"$Shortcut.WindowStyle = 7; "  # Minimized state
            f"$Shortcut.Save()"
        )
        subprocess.run(['powershell', '-Command', ps_cmd], capture_output=True, check=True)
        logger.info(f"Registered startup shortcut at: {shortcut_path}")
    except Exception as exc:
        logger.error(f"Failed to register startup shortcut: {exc}")


# ── Native Windows Hotkey Loop ────────────────────────────────────────────────

def main():
    # 1. Ensure startup registration is set
    register_startup()

    logger.info("Starting lightweight background hotkey listener...")
    user32 = ctypes.windll.user32
    
    # Hotkey Modifiers
    MOD_CONTROL = 0x0002
    MOD_SHIFT = 0x0004
    MOD_WIN = 0x0008
    
    # Virtual Keys
    VK_SPACE = 0x20
    VK_F23 = 0x86
    
    # ID 1: Ctrl + Shift + Space
    if not user32.RegisterHotKey(None, 1, MOD_CONTROL | MOD_SHIFT, VK_SPACE):
        logger.error("Native RegisterHotKey failed for Ctrl+Shift+Space")
    
    # ID 2: Win + Shift + F23 (AI/Copilot button)
    if not user32.RegisterHotKey(None, 2, MOD_WIN | MOD_SHIFT, VK_F23):
        logger.error("Native RegisterHotKey failed for Win+Shift+F23")

    logger.info("Global hotkeys active. Press Ctrl+Shift+Space or your AI key to open FOLM.")

    try:
        msg = wintypes.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) != 0:
            if msg.message == 0x0312: # WM_HOTKEY
                logger.info(f"WM_HOTKEY received. Opening browser tab at http://localhost:8000 ...")
                webbrowser.open("http://localhost:8000")
            user32.TranslateMessage(ctypes.byref(msg))
            user32.DispatchMessageW(ctypes.byref(msg))
    finally:
        user32.UnregisterHotKey(None, 1)
        user32.UnregisterHotKey(None, 2)
        logger.info("Hotkeys cleaned up successfully.")

if __name__ == "__main__":
    main()
