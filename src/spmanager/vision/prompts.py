"""Prompt construction for media quality/relevance analysis (Q04, Q06).

The prompt asks the vision model for a strict JSON object so responses can be
parsed deterministically. Kept model-agnostic: no vendor-specific features.
"""

from __future__ import annotations

from typing import Any

from ..models import MediaItem

ANALYSIS_INSTRUCTIONS = """\
You are a media quality analyst for a personal photo/video library.
Evaluate the attached image(s) and respond with ONLY a JSON object, no prose,
using exactly these keys:

{
  "quality_score": <float 0.0-1.0: technical/semantic quality of the image>,
  "relevance_score": <float 0.0-1.0: how meaningful/valuable the content is
                      for a personal library; accidental shots, blank walls,
                      unreadable screenshots score low>,
  "description": <short one-sentence description>,
  "tags": [<up to 8 short lowercase tags>],
  "issues": [<zero or more of: "blurry", "dark", "overexposed", "accidental",
              "duplicate-looking", "no-subject", "text-only">]
}

Judge conservatively: only flag issues you can clearly see. If the media is a
meaningful personal photo, relevance_score should be high even if technically
imperfect.\
"""


def _image_part(data_uri: str) -> dict[str, Any]:
    return {"type": "image_url", "image_url": {"url": data_uri}}


def build_analysis_messages(item: MediaItem, frames_base64: list[str]) -> list[dict[str, Any]]:
    """Build chat messages for analyzing one media item.

    ``frames_base64`` holds base64-encoded JPEG/PNG frames (one for photos,
    a sample of frames for videos — sampling strategy is Q06).
    """
    content: list[dict[str, Any]] = [{"type": "text", "text": ANALYSIS_INSTRUCTIONS}]
    for frame in frames_base64:
        content.append(_image_part(f"data:image/jpeg;base64,{frame}"))
    context = f"Media type: {item.media_type.value}. File name: {item.path.rsplit('/', 1)[-1]}."
    if item.duration_seconds is not None:
        context += f" Duration: {item.duration_seconds:.1f}s."
    content.append({"type": "text", "text": context})
    return [
        {"role": "system", "content": ANALYSIS_INSTRUCTIONS},
        {"role": "user", "content": content},
    ]
