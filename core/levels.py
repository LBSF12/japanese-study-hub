"""The level being studied (N3 or N2). Stored in LearnerPreference; switched from the sidebar."""

STUDY_LEVEL_CODES = ["N3", "N2"]
DEFAULT_STUDY_LEVEL = "N3"


def current_level():
    from .models import LearnerPreference

    level = LearnerPreference.load().current_level
    return level if level in STUDY_LEVEL_CODES else DEFAULT_STUDY_LEVEL
