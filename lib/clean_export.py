"""Pick the logo-free copy of a clip for API posting.

TikTok's Content Sharing Guidelines reject apps that post videos carrying a
watermark, logo, link or promotional text. The pipeline keeps two copies:

  outputs/<job>.final.mp4   branded (TakeKash Gaming logo) - Metricool and manual posts
  outputs/<job>.clean.mp4   no logo - TikTok API posts (written by skills/finalize.sh)

export_formats.py --watermark writes <name>_<fmt>.mp4 (clean) plus
<name>_<fmt>.branded.mp4, so its default output is already API-safe.
"""
import os

CLEAN_SUFFIX = ".clean.mp4"
FINAL_SUFFIX = ".final.mp4"
BRANDED_SUFFIX = ".branded.mp4"


class BrandedClipError(ValueError):
    """A branded copy was handed to an API publisher and no clean twin exists."""


def clean_for_api(path):
    """Return the logo-free file to post through an API.

    final.mp4 -> its .clean.mp4 twin when finalize made one (else the final
    itself, which means finalize ran with no logo). *.branded.mp4 -> its clean
    sibling, or BrandedClipError when there isn't one, so a logo can never be
    posted by mistake.
    """
    if path.endswith(FINAL_SUFFIX):
        twin = path[: -len(FINAL_SUFFIX)] + CLEAN_SUFFIX
        return twin if os.path.isfile(twin) else path
    if path.endswith(BRANDED_SUFFIX):
        twin = path[: -len(BRANDED_SUFFIX)] + ".mp4"
        if os.path.isfile(twin):
            return twin
        raise BrandedClipError(f"{os.path.basename(path)} carries the logo and has no clean copy; "
                               "re-export without --watermark or rerun finalize")
    return path
