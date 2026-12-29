"""How to install an optional package on this distribution, for the messages that suggest one."""

import shutil

# What we call it -> its packages in Debian/Ubuntu and in Arch/Manjaro.
PACKAGES = {
    "pillow": ("python3-pil", "python-pillow"),
    "pdftoppm": ("poppler-utils", "poppler"),
    "tray": ("python3-gi gir1.2-ayatanaappindicator3-0.1", "python-gobject gtk3 libayatana-appindicator"),
}


def install_command(name: str) -> str:
    debian, arch = PACKAGES[name]
    if shutil.which("pacman") and not shutil.which("apt"):
        return f"sudo pacman -S {arch}"
    return f"sudo apt install {debian}"
