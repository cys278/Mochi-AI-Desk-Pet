"""Mochi's look: soft cream, dumpling pink and cocoa text, shared by every window."""

CREAM = "#FFF8F3"
PINK = "#FFE1EA"
PINK_EDGE = "#F2C6D3"
PINK_STRONG = "#FF8FAB"
PINK_HOVER = "#FF6F91"
COCOA = "#4A3B40"
MUTED = "#A08A90"
ROSE_TEXT = "#B4566F"

# Applied to the whole app: menus and the few system dialogs left (like "delete all data?")
APP = f"""
QMenu {{
    background: {CREAM}; color: {COCOA};
    border: 1.5px solid {PINK_EDGE}; border-radius: 14px;
    padding: 6px; font-size: 13px;
}}
QMenu::item {{ padding: 6px 18px 6px 14px; border-radius: 9px; margin: 1px 2px; }}
QMenu::item:selected {{ background: {PINK}; color: {COCOA}; }}
QMenu::item:disabled {{ color: {MUTED}; }}
QMenu::separator {{ height: 1px; background: {PINK_EDGE}; margin: 5px 10px; }}
QMenu::indicator {{ width: 14px; height: 14px; margin-left: 4px; }}
QMenu::right-arrow {{ width: 8px; height: 8px; }}
QMessageBox {{ background: {CREAM}; }}
QMessageBox QLabel {{ color: {COCOA}; font-size: 13px; }}
QMessageBox QPushButton {{
    background: {PINK}; color: {COCOA}; border: 1px solid {PINK_EDGE};
    border-radius: 10px; padding: 6px 18px; min-width: 70px;
}}
QMessageBox QPushButton:hover {{ background: #FFC9D6; }}
QMessageBox QPushButton:default {{ background: {PINK_STRONG}; color: white; border: none; }}
"""

CHAT = f"""
#card {{ background: {CREAM}; border: 1.5px solid {PINK_EDGE}; border-radius: 20px; }}
#title {{ color: {COCOA}; font-size: 15px; font-weight: 600; }}
#status {{ color: {MUTED}; font-size: 11px; }}
#hbtn {{
    background: {PINK}; color: {ROSE_TEXT}; border: none; border-radius: 11px;
    min-width: 22px; max-width: 22px; min-height: 22px; max-height: 22px;
    font-size: 13px; font-weight: bold; padding: 0;
}}
#hbtn:hover {{ background: #FFC9D6; }}
#scroll, #msgs {{ background: transparent; border: none; }}
#mochi_msg {{
    background: {PINK}; color: {COCOA}; border-radius: 14px;
    border-bottom-left-radius: 4px; padding: 8px 11px; font-size: 13px;
}}
#user_msg {{
    background: {COCOA}; color: {CREAM}; border-radius: 14px;
    border-bottom-right-radius: 4px; padding: 8px 11px; font-size: 13px;
}}
#chip {{
    background: white; color: {ROSE_TEXT}; border: 1px solid {PINK_EDGE};
    border-radius: 12px; padding: 4px 10px; font-size: 12px;
}}
#chip:hover {{ background: {PINK}; }}
#input {{
    background: white; border: 1.5px solid {PINK_EDGE}; border-radius: 17px;
    padding: 7px 13px; color: {COCOA}; font-size: 13px;
    selection-background-color: {PINK_STRONG};
}}
#input:focus {{ border-color: {PINK_STRONG}; }}
#send {{
    background: {PINK_STRONG}; color: white; border: none; border-radius: 17px;
    min-width: 34px; max-width: 34px; min-height: 34px; max-height: 34px;
    font-size: 16px; font-weight: bold; padding: 0;
}}
#send:hover {{ background: {PINK_HOVER}; }}
#mic {{
    background: {PINK}; color: {ROSE_TEXT}; border: none; border-radius: 17px;
    min-width: 34px; max-width: 34px; min-height: 34px; max-height: 34px; font-size: 15px; padding: 0;
}}
#mic:hover {{ background: #FFC9D6; }}
#mic[live="true"] {{ background: {PINK_STRONG}; color: white; }}
#send:disabled {{ background: {PINK_EDGE}; }}
QScrollBar:vertical {{ width: 6px; background: transparent; margin: 2px; }}
QScrollBar::handle:vertical {{ background: {PINK_EDGE}; border-radius: 3px; min-height: 24px; }}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{ background: transparent; }}
"""
