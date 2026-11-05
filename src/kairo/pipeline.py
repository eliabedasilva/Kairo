"""End-to-end pipeline: video -> 2x3 png(s) with cut choice."""

import json
from pathlib import Path

import kairo.frames as frames_mod
import kairo.render as render_mod
from kairo.agent_find import find_cuts
from kairo.agent_rank import rank_cuts
from kairo.transcribe import transcribe


def _select(rank: dict, cut: str | int) -> list[dict]:
    """Resolve cut choice to a list of detail dicts."""
    details_by_id = {detail["id"]: detail for detail in rank["details"]}
    if cut == "winner":
        return [details_by_id[rank["winner_id"]]]
    if cut == "all":
        return [details_by_id[cut_id] for cut_id in rank["ranked_ids"]]
    if cut not in details_by_id:
        raise ValueError(f"unknown cut id: {cut} (ranked: {rank['ranked_ids']})")
    return [details_by_id[cut]]


def _with_suffix(path: str | Path, suffix: str) -> Path:
    output_path = Path(path)
    return output_path.with_name(f"{output_path.stem}{suffix}{output_path.suffix or '.png'}")


def load_transcript(transcript_path: str | Path | None) -> list[dict] | None:
    """Load a cached transcript JSON, or None when it does not exist."""
    if transcript_path is None:
        return None
    cached = Path(transcript_path)
    if not cached.exists():
        return None
    return json.loads(cached.read_text(encoding="utf-8"))


def default_transcript_path(video: str | Path) -> Path:
    """Default cache location for the video transcript (git-ignored)."""
    return Path("data/outputs") / f"{Path(video).stem}.transcript.json"


def run(
    video: str | Path,
    output: str | Path = "data/outputs/kairo.png",
    provider: str = "ollama",
    cut: str | int = "winner",
    language: str = "pt",
    transcript_path: str | Path | None = None,
) -> list[str]:
    """Run transcribe -> find -> rank -> frames -> render. Returns png paths."""
    transcript = load_transcript(transcript_path)
    if transcript is None:
        transcript = transcribe(video, language=language)
        cache_path = Path(transcript_path) if transcript_path else default_transcript_path(video)
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        cache_path.write_text(json.dumps(transcript, ensure_ascii=False, indent=2), encoding="utf-8")
    cuts = find_cuts(transcript, provider=provider, output_path="data/outputs/cuts.json")
    rank = rank_cuts(cuts, transcript, provider=provider, output_path="data/outputs/rank.json")
    chosen = _select(rank, cut)
    output_paths: list[str] = []
    multi = cut == "all" and len(chosen) > 1
    for detail in chosen:
        subtitles = detail["subtitles"]
        frames = [
            frames_mod.extract_best_frame(video, float(sub["start"]), float(sub["end"]))
            for sub in subtitles
        ]
        image = render_mod.render_grid(frames, [sub["text"] for sub in subtitles])
        dest = _with_suffix(output, f"_{detail['id']}") if multi else Path(output)
        dest.parent.mkdir(parents=True, exist_ok=True)
        image.save(str(dest))
        output_paths.append(str(dest))
    return output_paths
