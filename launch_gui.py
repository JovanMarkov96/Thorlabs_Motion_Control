"""Launch the installed GUI using the active Python environment."""

def main():
    from ThorlabsMotionControl.gui import main as gui_main
    return gui_main()

if __name__ == "__main__":
    main()
