"""
StoryGen AI — Backend AI Story Engine

Zero-dependency REST client supporting Google Gemini and OpenAI APIs.
Reads API keys strictly from environment variables (or a local gitignored .env file).
Never exposes API keys to the frontend.

Returns structured JSON objects for every chapter:
  {
    "chapterTitle": str,
    "content": str,            # Multi-paragraph readable story with dialogue
    "choices": [{"id": "A", "label": str, "hint": str}, ...],
    "storyContext": str,       # Running continuity summary
    "progressPercent": int,    # 0..100 estimated narrative arc progress
    "isCompleted": bool,
    "endingType": str | None   # Happy Ending | Tragic Ending | Secret Ending | Unexpected Ending | Neutral Ending
  }
"""

from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

BASE_DIR = Path(__file__).resolve().parent
ENV_FILE = BASE_DIR / ".env"

ENDING_TYPES = (
    "Happy Ending",
    "Tragic Ending",
    "Secret Ending",
    "Unexpected Ending",
    "Neutral Ending",
)

LENGTH_GUIDANCE = {
    "Short": {
        "targetChapters": 4,
        "wordsPerChapter": "170-230 words",
        "description": "Tight, punchy pacing aiming for a satisfying natural conclusion around chapter 4.",
    },
    "Medium": {
        "targetChapters": 6,
        "wordsPerChapter": "230-310 words",
        "description": "Balanced novel-like pacing aiming for a natural conclusion around chapter 6-7.",
    },
    "Long": {
        "targetChapters": 9,
        "wordsPerChapter": "290-390 words",
        "description": "Rich, immersive multi-arc storytelling aiming for a natural conclusion around chapter 9-10.",
    },
}

CHOICE_LETTERS = ["A", "B", "C", "D"]


class AIError(Exception):
    """Raised when AI generation fails or is not configured."""

    def __init__(self, message: str, status: int = 502) -> None:
        super().__init__(message)
        self.message = message
        self.status = status


def _load_dotenv_if_present() -> None:
    """Load simple KEY=VALUE lines from .env without overriding real environment vars."""
    if not ENV_FILE.exists():
        return
    try:
        for raw_line in ENV_FILE.read_text(encoding="utf-8").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, val = line.split("=", 1)
            key = key.strip()
            val = val.strip().strip('"').strip("'")
            if key and key not in os.environ:
                os.environ[key] = val
    except OSError:
        pass


def _mask_key(key: str) -> str:
    """Return a non-secret masked hint for UI display only."""
    cleaned = key.strip()
    if len(cleaned) <= 4:
        return "••••"
    return f"••••{cleaned[-4:]}"


def get_ai_status() -> dict[str, Any]:
    """Return safe, non-secret status describing which AI provider is configured."""
    _load_dotenv_if_present()
    gemini_key = os.environ.get("GEMINI_API_KEY", "").strip()
    openai_key = os.environ.get("OPENAI_API_KEY", "").strip()
    provider = None
    model = None
    key_hint = None
    if gemini_key:
        provider = "gemini"
        model = os.environ.get("GEMINI_MODEL", "gemini-3.5-flash-lite").strip() or "gemini-3.5-flash-lite"
        key_hint = _mask_key(gemini_key)
    elif openai_key:
        provider = "openai"
        model = os.environ.get("OPENAI_MODEL", "gpt-4o-mini").strip() or "gpt-4o-mini"
        key_hint = _mask_key(openai_key)

    return {
        "configured": provider is not None,
        "provider": provider,
        "model": model,
        "keyHint": key_hint,
        "supportedEnvVars": ["GEMINI_API_KEY", "OPENAI_API_KEY"],
    }


def save_ai_config(provider: str, api_key: str, model: str = "") -> dict[str, Any]:
    """Persist AI provider credentials to the local gitignored .env and activate immediately."""
    provider_clean = provider.strip().lower()
    key_clean = api_key.strip()
    model_clean = model.strip()

    if provider_clean not in ("gemini", "openai"):
        raise AIError("Please choose either Google Gemini or OpenAI.", status=400)
    if len(key_clean) < 10:
        raise AIError("Please enter a valid API key.", status=400)

    if provider_clean == "gemini":
        selected_model = model_clean or "gemini-3.5-flash-lite"
        os.environ["GEMINI_API_KEY"] = key_clean
        os.environ["GEMINI_MODEL"] = selected_model
        os.environ.pop("OPENAI_API_KEY", None)
        lines = [
            "# StoryGen AI — Local environment configuration (gitignored)",
            f"GEMINI_API_KEY={key_clean}",
            f"GEMINI_MODEL={selected_model}",
            "",
        ]
    else:
        selected_model = model_clean or "gpt-4o-mini"
        os.environ["OPENAI_API_KEY"] = key_clean
        os.environ["OPENAI_MODEL"] = selected_model
        os.environ.pop("GEMINI_API_KEY", None)
        lines = [
            "# StoryGen AI — Local environment configuration (gitignored)",
            f"OPENAI_API_KEY={key_clean}",
            f"OPENAI_MODEL={selected_model}",
            "",
        ]

    try:
        ENV_FILE.write_text("\n".join(lines), encoding="utf-8")
    except OSError as exc:
        raise AIError(f"Could not save configuration to backend: {exc}", status=500)

    return get_ai_status()


def _extract_json_object(text: str) -> dict[str, Any]:
    """Robustly parse a JSON object from model output."""
    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned, flags=re.IGNORECASE)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    try:
        parsed = json.loads(cleaned)
        if isinstance(parsed, dict):
            return parsed
    except json.JSONDecodeError:
        pass

    match = re.search(r"\{[\s\S]*\}", cleaned)
    if match:
        try:
            parsed = json.loads(match.group(0))
            if isinstance(parsed, dict):
                return parsed
        except json.JSONDecodeError:
            pass
    raise AIError("The AI model returned an invalid response format. Please try again.", status=502)


def _call_gemini(system_prompt: str, user_prompt: str, temperature: float = 0.85) -> dict[str, Any]:
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    model = os.environ.get("GEMINI_MODEL", "gemini-3.5-flash-lite").strip() or "gemini-3.5-flash-lite"
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"

    payload = {
        "systemInstruction": {
            "parts": [{"text": system_prompt}],
        },
        "contents": [
            {
                "role": "user",
                "parts": [{"text": user_prompt}],
            }
        ],
        "generationConfig": {
            "temperature": temperature,
            "responseMimeType": "application/json",
        },
    }

    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )

    try:
        with urllib.request.urlopen(req, timeout=45) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="ignore")[:240]
        raise AIError(f"Gemini API request failed (HTTP {exc.code}). Please verify your API key and quota. {detail}", status=502)
    except urllib.error.URLError as exc:
        raise AIError(f"Could not connect to Gemini API: {exc.reason}", status=502)
    except TimeoutError:
        raise AIError("The AI story generator timed out. Please try again.", status=504)

    candidates = data.get("candidates") or []
    if not candidates:
        raise AIError("Gemini returned no content. Please try a different choice or prompt.", status=502)

    parts = (candidates[0].get("content") or {}).get("parts") or []
    text = "".join(part.get("text", "") for part in parts if isinstance(part, dict))
    if not text.strip():
        raise AIError("Gemini returned an empty response. Please try again.", status=502)

    return _extract_json_object(text)


def _call_openai(system_prompt: str, user_prompt: str, temperature: float = 0.85) -> dict[str, Any]:
    api_key = os.environ.get("OPENAI_API_KEY", "").strip()
    model = os.environ.get("OPENAI_MODEL", "gpt-4o-mini").strip() or "gpt-4o-mini"
    url = "https://api.openai.com/v1/chat/completions"

    payload = {
        "model": model,
        "temperature": temperature,
        "response_format": {"type": "json_object"},
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
    }

    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key}",
        },
        method="POST",
    )

    try:
        with urllib.request.urlopen(req, timeout=45) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="ignore")[:240]
        raise AIError(f"OpenAI API request failed (HTTP {exc.code}). Please verify your API key and quota. {detail}", status=502)
    except urllib.error.URLError as exc:
        raise AIError(f"Could not connect to OpenAI API: {exc.reason}", status=502)
    except TimeoutError:
        raise AIError("The AI story generator timed out. Please try again.", status=504)

    choices = data.get("choices") or []
    if not choices:
        raise AIError("OpenAI returned no content. Please try again.", status=502)

    text = ((choices[0].get("message") or {}).get("content")) or ""
    if not text.strip():
        raise AIError("OpenAI returned an empty response. Please try again.", status=502)

    return _extract_json_object(text)


def _call_ai_json(system_prompt: str, user_prompt: str, temperature: float = 0.85) -> dict[str, Any]:
    status = get_ai_status()
    if not status["configured"]:
        raise AIError(
            "No AI API key is configured on the server. Set GEMINI_API_KEY or OPENAI_API_KEY in your environment (or a local .env file) and restart the server.",
            status=503,
        )
    if status["provider"] == "gemini":
        return _call_gemini(system_prompt, user_prompt, temperature=temperature)
    return _call_openai(system_prompt, user_prompt, temperature=temperature)


def _normalize_chapter_result(
    raw: dict[str, Any],
    choices_count: int,
    chapter_number: int,
    target_chapters: int,
    force_complete: bool = False,
) -> dict[str, Any]:
    chapter_title = str(raw.get("chapterTitle", "")).strip() or f"Chapter {chapter_number:02d}"
    content = str(raw.get("content", "")).strip()
    if not content:
        raise AIError("The AI returned an empty chapter. Please try again.", status=502)

    story_context = str(raw.get("storyContext", "")).strip()
    is_completed = True if force_complete else bool(raw.get("isCompleted", False))

    raw_ending = raw.get("endingType")
    ending_type: str | None = None
    if is_completed:
        if isinstance(raw_ending, str) and raw_ending.strip() in ENDING_TYPES:
            ending_type = raw_ending.strip()
        else:
            ending_type = "Neutral Ending"

    raw_choices = raw.get("choices") or []
    normalized_choices: list[dict[str, str]] = []
    if not is_completed:
        for idx in range(choices_count):
            letter = CHOICE_LETTERS[idx]
            if idx < len(raw_choices) and isinstance(raw_choices[idx], dict):
                label = str(raw_choices[idx].get("label", "")).strip()
                hint = str(raw_choices[idx].get("hint", "")).strip()
            elif idx < len(raw_choices) and isinstance(raw_choices[idx], str):
                label = raw_choices[idx].strip()
                hint = ""
            else:
                label = ""
                hint = ""
            if label:
                normalized_choices.append({"id": letter, "label": label, "hint": hint})

        if len(normalized_choices) < 2:
            raise AIError("The AI did not generate enough decision choices. Please try again.", status=502)

    try:
        progress = int(raw.get("progressPercent", 0))
    except (TypeError, ValueError):
        progress = 0

    if is_completed:
        progress = 100
    else:
        estimated = int(round((chapter_number / max(target_chapters, 1)) * 90))
        progress = max(10, min(95, progress if 10 <= progress <= 95 else estimated))

    return {
        "chapterTitle": chapter_title,
        "content": content,
        "choices": normalized_choices,
        "storyContext": story_context,
        "progressPercent": progress,
        "isCompleted": is_completed,
        "endingType": ending_type,
    }


SYSTEM_PROMPT = """You are StoryGen AI, a master interactive fiction novelist and game master.
You write immersive, vivid, emotionally engaging Choose Your Own Story chapters in clean, readable paragraphs with natural character dialogue.

Strict rules:
1. Always write in second-person ("you") anchored around the user's chosen Character Name when appropriate.
2. Strictly honor the story's genre, tone, difficulty, length, previous chapters, previous choices, clues, objects, and character relationships.
3. Every choice option MUST be meaningfully distinct, lead down a genuinely different branch, and feel natural to the scene.
4. Never repeat phrasing or events from earlier chapters. Maintain tight continuity.
5. Never contradict established facts in the running storyContext.
6. Output ONLY valid JSON matching the exact requested schema — no markdown fences, no commentary outside JSON."""


def suggest_story_title(genre: str, tone: str, character_name: str) -> str:
    """Ask the AI to suggest a compelling story title."""
    prompt = f"""Suggest ONE original, evocative, literary title for an interactive story.
Genre: {genre}
Tone: {tone}
Main character name: {character_name or 'unnamed protagonist'}

Return ONLY valid JSON:
{{"title": "Your Suggested Title"}}"""
    raw = _call_ai_json(
        "You are an expert book editor who crafts memorable, atmospheric titles. Return ONLY JSON.",
        prompt,
        temperature=0.95,
    )
    title = str(raw.get("title", "")).strip().strip('"')
    if not title:
        raise AIError("Could not generate a title suggestion. Please try again.", status=502)
    return title[:90]


def generate_opening_chapter(story: dict[str, Any]) -> dict[str, Any]:
    """Generate Chapter 01 for a brand new interactive story."""
    length_cfg = LENGTH_GUIDANCE.get(story["length"], LENGTH_GUIDANCE["Medium"])
    choices_count = int(story["choices_count"])
    letters = ", ".join(CHOICE_LETTERS[:choices_count])

    prompt = f"""Create Chapter 01 of a brand new interactive story.

Story Title: {story['title']}
Genre: {story['genre']}
Tone: {story['tone']}
Difficulty: {story['difficulty']}
Target Length: {story['length']} ({length_cfg['description']})
Protagonist / Character Name: {story['character_name']}
Word count target for this chapter: {length_cfg['wordsPerChapter']}
Number of choices required at the end: {choices_count} (IDs: {letters})

End the chapter on a compelling decision moment directly connected to the scene.

Return ONLY valid JSON with this exact schema:
{{
  "chapterTitle": "Short evocative chapter title without the word Chapter 1",
  "content": "Multi-paragraph narrative separated by double newlines (\\n\\n), including vivid scene setting and natural character dialogue.",
  "choices": [
    {{"id": "A", "label": "Distinct concrete action", "hint": "Brief subtle consequence or mood cue"}}
  ],
  "storyContext": "Concise factual continuity log: setting, protagonist state, key NPCs, clues/objects, active mystery/conflict.",
  "progressPercent": 15,
  "isCompleted": false,
  "endingType": null
}}"""

    raw = _call_ai_json(SYSTEM_PROMPT, prompt, temperature=0.88)
    return _normalize_chapter_result(
        raw,
        choices_count=choices_count,
        chapter_number=1,
        target_chapters=length_cfg["targetChapters"],
        force_complete=False,
    )


def _format_history_for_prompt(chapters: list[dict[str, Any]]) -> str:
    """Serialize recent chapters + all previous decision summaries compactly."""
    lines: list[str] = []
    for ch in chapters:
        num = ch["chapter_number"]
        title = ch["chapter_title"]
        chosen = ch.get("selected_choice")
        choice_note = f" | Player chose: {chosen}" if chosen else ""
        # Include full content for the most recent 2 chapters, concise excerpt for older ones
        if num >= len(chapters) - 1:
            body = ch["content"]
        else:
            body = ch["content"][:420].strip() + ("..." if len(ch["content"]) > 420 else "")
        lines.append(f"--- Chapter {num:02d}: {title}{choice_note} ---\n{body}")
    return "\n\n".join(lines)


def generate_next_chapter(
    story: dict[str, Any],
    chapters: list[dict[str, Any]],
    story_context: str,
    selected_choice_text: str,
    next_chapter_number: int,
) -> dict[str, Any]:
    """Generate the next chapter strictly reacting to the user's decision."""
    length_cfg = LENGTH_GUIDANCE.get(story["length"], LENGTH_GUIDANCE["Medium"])
    choices_count = int(story["choices_count"])
    target = length_cfg["targetChapters"]
    letters = ", ".join(CHOICE_LETTERS[:choices_count])
    history_text = _format_history_for_prompt(chapters)

    ending_note = (
        f"This story is approaching its target length ({target} chapters). "
        f"If the main objective is naturally achieved, the conflict resolves, or the character reaches a logical conclusion, "
        f"set isCompleted to true, leave choices as [], and pick an appropriate endingType from: {', '.join(ENDING_TYPES)}. "
        f"Otherwise continue building toward the climax."
        if next_chapter_number >= target
        else "Keep the story advancing naturally. Only set isCompleted to true early if a dramatic tragic or secret ending logically occurs from a high-stakes choice."
    )

    prompt = f"""Continue the interactive story based DIRECTLY on the player's latest decision.

Story Title: {story['title']}
Genre: {story['genre']}
Tone: {story['tone']}
Difficulty: {story['difficulty']}
Target Length: {story['length']} (target ~{target} chapters)
Protagonist / Character Name: {story['character_name']}
Word count target for this chapter: {length_cfg['wordsPerChapter']}
Next Chapter Number: {next_chapter_number:02d}

Running Story Context & Continuity Facts:
{story_context}

Previous Story Events & Decisions:
{history_text}

THE PLAYER JUST CHOSE:
"{selected_choice_text}"

Instructions:
- Open Chapter {next_chapter_number:02d} by directly showing the immediate, authentic consequence of the player choosing "{selected_choice_text}".
- Do NOT ignore or soften the choice. Adapt characters, clues, danger level, and relationships accordingly.
- {ending_note}
- If isCompleted is false, provide exactly {choices_count} distinct choices (IDs: {letters}).

Return ONLY valid JSON with this exact schema:
{{
  "chapterTitle": "Short evocative chapter title",
  "content": "Multi-paragraph narrative separated by double newlines (\\n\\n), including dialogue and vivid details.",
  "choices": [
    {{"id": "A", "label": "Distinct concrete action", "hint": "Brief subtle consequence cue"}}
  ],
  "storyContext": "Updated factual continuity log preserving all important earlier facts plus new events, clues, objects, and relationships.",
  "progressPercent": {min(95, int(round((next_chapter_number / max(target, 1)) * 90)))},
  "isCompleted": false,
  "endingType": null
}}"""

    raw = _call_ai_json(SYSTEM_PROMPT, prompt, temperature=0.86)
    return _normalize_chapter_result(
        raw,
        choices_count=choices_count,
        chapter_number=next_chapter_number,
        target_chapters=target,
        force_complete=False,
    )


def generate_ending_chapter(
    story: dict[str, Any],
    chapters: list[dict[str, Any]],
    story_context: str,
    ending_chapter_number: int,
) -> dict[str, Any]:
    """Generate a satisfying final chapter when the user chooses End Story."""
    length_cfg = LENGTH_GUIDANCE.get(story["length"], LENGTH_GUIDANCE["Medium"])
    history_text = _format_history_for_prompt(chapters)

    prompt = f"""The player has decided to conclude their adventure now. Write a rich, emotionally resonant FINAL chapter that honors every decision, clue, object, and relationship built so far.

Story Title: {story['title']}
Genre: {story['genre']}
Tone: {story['tone']}
Difficulty: {story['difficulty']}
Protagonist / Character Name: {story['character_name']}
Final Chapter Number: {ending_chapter_number:02d}

Running Story Context & Continuity Facts:
{story_context}

Previous Story Events & Decisions:
{history_text}

Instructions:
- Bring the central conflict or journey to a satisfying, believable close.
- Set isCompleted to true.
- Leave choices as an empty array [].
- Choose the single most fitting endingType from: {', '.join(ENDING_TYPES)}.
- Set progressPercent to 100.

Return ONLY valid JSON with this exact schema:
{{
  "chapterTitle": "Short evocative finale title",
  "content": "Multi-paragraph final chapter separated by double newlines (\\n\\n).",
  "choices": [],
  "storyContext": "Final summary of how the story ended and what became of key characters and clues.",
  "progressPercent": 100,
  "isCompleted": true,
  "endingType": "Happy Ending"
}}"""

    raw = _call_ai_json(SYSTEM_PROMPT, prompt, temperature=0.82)
    return _normalize_chapter_result(
        raw,
        choices_count=0,
        chapter_number=ending_chapter_number,
        target_chapters=length_cfg["targetChapters"],
        force_complete=True,
    )
