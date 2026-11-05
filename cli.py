"""Kairo CLI: video -> 2x3 png(s)."""

import typer

from kairo.pipeline import run

app = typer.Typer()


@app.command()
def main(
    video: str = typer.Argument(..., help="Input video file"),
    output: str = typer.Option("data/outputs/kairo.png", "--output", "-o", help="Output png path"),
    provider: str = typer.Option("ollama", help="LLM provider: ollama|openrouter"),
    cut: str = typer.Option("winner", help="Cut id, 'winner' or 'all'"),
    all_cuts: bool = typer.Option(False, "--all", help="Render one png per ranked cut"),
    language: str = typer.Option("pt", help="Transcription language (e.g. pt, en)"),
    transcript: str | None = typer.Option(None, help="Reuse a transcript JSON instead of transcribing"),
) -> None:
    """Render the 2x3 story image from a short video."""
    choice = "all" if all_cuts else cut
    try:
        cut_id: str | int = int(choice) if choice not in ("winner", "all") else choice
    except ValueError:
        cut_id = choice
    paths = run(video, output=output, provider=provider, cut=cut_id, language=language, transcript_path=transcript)
    for rendered in paths:
        typer.echo(rendered)


if __name__ == "__main__":
    app()
