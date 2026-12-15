"""Single source of truth for founder-led Empathra SDR mail signature."""
import os


def text_signature():
    addr = os.getenv("BUSINESS_POSTAL_ADDRESS", "565 Level Creek Rd Suite A, Sugar Hill, GA 30518").strip()
    return (
        "Anthony Clark\n"
        "Founder | Empathra Health\n"
        "Patient access, built for behavioral health\n"
        "https://empathra.ai\n"
        "sales@empathra.ai\n\n"
        "Empathra Health\n" + addr + "\n"
    )
