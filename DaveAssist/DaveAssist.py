# Charlie is a genius. May he be sorely missed. May this code stand as a testament to his brilliance and kindness. - God, The Buddha, Allah, The Suite of Nordic Gods (Minus Odin, he's a jealous boy)
import json
import os
import re
import threading
from dataclasses import dataclass
from datetime import datetime, timezone
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from dotenv import load_dotenv
from flask import Flask, jsonify, redirect, render_template, request, send_file, url_for
from werkzeug.utils import secure_filename

load_dotenv()


BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
CONFIG_PATH = DATA_DIR / "config" / "settings.json"
ALGORITHM_DIR = DATA_DIR / "algorithms"
LOG_PATH = DATA_DIR / "logs" / "assistant.log"
KEYWORDS_DIR = BASE_DIR / "keywords"
ALGORITHM_ASSETS_DIR = ALGORITHM_DIR / "assets"
DRUG_GUIDELINES_PATH = DATA_DIR / "config" / "drug-guidelines.json"

ALGORITHM_MEDIA_EXTENSIONS = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg", ".pdf"}
AGE_GROUP_OPTIONS = {"adult", "child", "all"}

DEFAULT_SETTINGS: Dict[str, Any] = {
    "assistant": {
        "wake_word_enabled": True,
        "wake_word_sensitivity": 0.5,
        "wake_word_keyword_path": "",
        "porcupine_access_key": "",
        "utterance_seconds": 4.0,
        "auto_start_listener": False,
    },
    "stt": {
        "model": "small.en",
    },
    "calculator": {
        "enabled": True,
        "default_weight_kg": 70.0,
        "max_single_dose_mg": 1000.0,
        "rounding_step_mg": 5.0,
    },
}

DEFAULT_DRUG_GUIDELINES: Dict[str, Any] = {
    "version": "1.0",
    "drugs": [
        {
            "id": "propofol",
            "name": "Propofol",
            "rules": [
                {
                    "id": "propofol-induction-adult",
                    "label": "Induction dose (adult)",
                    "age_group": "adult",
                    "route": "iv",
                    "context": "induction",
                    "mg_per_kg": 2.0,
                    "max_single_dose_mg": 250.0,
                    "rounding_step_mg": 5.0,
                },
                {
                    "id": "propofol-induction-child",
                    "label": "Induction dose (child)",
                    "age_group": "child",
                    "route": "iv",
                    "context": "induction",
                    "mg_per_kg": 2.5,
                    "max_single_dose_mg": 250.0,
                    "rounding_step_mg": 5.0,
                },
            ],
        },
        {
            "id": "ketamine",
            "name": "Ketamine",
            "rules": [
                {
                    "id": "ketamine-induction-adult",
                    "label": "Induction dose (adult)",
                    "age_group": "adult",
                    "route": "iv",
                    "context": "induction",
                    "mg_per_kg": 1.5,
                    "max_single_dose_mg": 200.0,
                    "rounding_step_mg": 5.0,
                },
                {
                    "id": "ketamine-induction-child",
                    "label": "Induction dose (child)",
                    "age_group": "child",
                    "route": "iv",
                    "context": "induction",
                    "mg_per_kg": 2.0,
                    "max_single_dose_mg": 200.0,
                    "rounding_step_mg": 5.0,
                },
            ],
        },
        {
            "id": "fentanyl",
            "name": "Fentanyl",
            "rules": [
                {
                    "id": "fentanyl-analgesia-adult",
                    "label": "Analgesia dose (adult)",
                    "age_group": "adult",
                    "route": "iv",
                    "context": "analgesia",
                    "mg_per_kg": 0.001,
                    "max_single_dose_mg": 0.2,
                    "rounding_step_mg": 0.005,
                },
                {
                    "id": "fentanyl-analgesia-child",
                    "label": "Analgesia dose (child)",
                    "age_group": "child",
                    "route": "iv",
                    "context": "analgesia",
                    "mg_per_kg": 0.001,
                    "max_single_dose_mg": 0.1,
                    "rounding_step_mg": 0.005,
                },
            ],
        },
    ],
}


def _ensure_directories() -> None:
    (DATA_DIR / "config").mkdir(parents=True, exist_ok=True)
    ALGORITHM_DIR.mkdir(parents=True, exist_ok=True)
    ALGORITHM_ASSETS_DIR.mkdir(parents=True, exist_ok=True)
    (DATA_DIR / "logs").mkdir(parents=True, exist_ok=True)
    KEYWORDS_DIR.mkdir(parents=True, exist_ok=True)


class SettingsStore:
    def __init__(self, path: Path):
        self.path = path
        self._lock = threading.Lock()

    def load(self) -> Dict[str, Any]:
        with self._lock:
            if not self.path.exists():
                merged = json.loads(json.dumps(DEFAULT_SETTINGS))
            else:
                try:
                    data = json.loads(self.path.read_text(encoding="utf-8"))
                except (json.JSONDecodeError, OSError):
                    data = {}
                merged = json.loads(json.dumps(DEFAULT_SETTINGS))
                _deep_update(merged, data)
            env_key = os.environ.get("DAVEASSIST_PORCUPINE_ACCESS_KEY")
            if env_key:
                merged["assistant"]["porcupine_access_key"] = env_key
            env_kw_path = os.environ.get("DAVEASSIST_WAKE_WORD_KEYWORD_PATH")
            if env_kw_path:
                merged["assistant"]["wake_word_keyword_path"] = env_kw_path
            env_stt_model = os.environ.get("DAVEASSIST_STT_MODEL")
            if env_stt_model:
                merged["stt"]["model"] = env_stt_model
            return merged

    def save(self, settings: Dict[str, Any]) -> None:
        with self._lock:
            self.path.write_text(json.dumps(settings, indent=2), encoding="utf-8")


class AlgorithmStore:
    def __init__(self, directory: Path):
        self.directory = directory

    def list_algorithms(self) -> List[Dict[str, Any]]:
        algorithms: List[Dict[str, Any]] = []
        for file in sorted(self.directory.glob("*.json")):
            try:
                algorithms.append(json.loads(file.read_text(encoding="utf-8")))
            except (json.JSONDecodeError, OSError):
                continue
        return algorithms

    def get_algorithm(self, algorithm_id: str) -> Optional[Dict[str, Any]]:
        path = self.directory / f"{algorithm_id}.json"
        if not path.exists():
            return None
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            return None


class DrugGuidelineStore:
    def __init__(self, path: Path):
        self.path = path
        self._lock = threading.Lock()

    def load(self) -> Dict[str, Any]:
        with self._lock:
            if not self.path.exists():
                return json.loads(json.dumps(DEFAULT_DRUG_GUIDELINES))
            try:
                data = json.loads(self.path.read_text(encoding="utf-8"))
            except (json.JSONDecodeError, OSError):
                data = {}

            merged = json.loads(json.dumps(DEFAULT_DRUG_GUIDELINES))
            _deep_update(merged, data)
            return merged

    def save(self, payload: Dict[str, Any]) -> None:
        with self._lock:
            self.path.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    def list_drugs(self) -> List[Dict[str, str]]:
        data = self.load()
        items: List[Dict[str, str]] = []
        for drug in data.get("drugs", []):
            items.append({"id": str(drug.get("id", "")), "name": str(drug.get("name", ""))})
        return [item for item in items if item["id"] and item["name"]]

    def find_matching_rule(
        self,
        drug_id: str,
        age_group: Optional[str],
        route: Optional[str],
        context: Optional[str],
    ) -> Tuple[Optional[Dict[str, Any]], Optional[Dict[str, Any]]]:
        normalized_drug = _slugify(drug_id)
        normalized_age = _normalize_optional(age_group)
        normalized_route = _normalize_optional(route)
        normalized_context = _normalize_optional(context)

        payload = self.load()
        for drug in payload.get("drugs", []):
            if _slugify(str(drug.get("id", ""))) != normalized_drug:
                continue

            matched_rule: Optional[Dict[str, Any]] = None
            matched_score = -1
            for rule in drug.get("rules", []):
                score = _rule_match_score(rule, normalized_age, normalized_route, normalized_context)
                if score < 0:
                    continue
                if score > matched_score:
                    matched_score = score
                    matched_rule = rule

            return drug, matched_rule

        return None, None


@dataclass
class IntentMatch:
    algorithm: Optional[Dict[str, Any]]
    score: float
    phrase: str
    branch_id: Optional[str] = None
    step_index: Optional[int] = None


class IntentMatcher:
    def __init__(self, minimum_score: float = 0.55):
        self.minimum_score = minimum_score

    def match(self, phrase: str, algorithms: List[Dict[str, Any]]) -> IntentMatch:
        normalized_phrase = _normalize(phrase)
        best_algorithm: Optional[Dict[str, Any]] = None
        best_score = 0.0
        best_branch_id: Optional[str] = None
        best_step_index: Optional[int] = None

        for algorithm in algorithms:
            candidates = [algorithm.get("title", "")] + algorithm.get("aliases", [])
            for candidate in candidates:
                score = SequenceMatcher(None, normalized_phrase, _normalize(candidate)).ratio()
                if score > best_score:
                    best_score = score
                    best_algorithm = algorithm
                    best_branch_id = None
                    best_step_index = None

            for branch in algorithm.get("branches", []):
                branch_id = str(branch.get("id", "")) or None
                branch_candidates = [branch.get("label", "")] + branch.get("aliases", [])
                for candidate in branch_candidates:
                    score = SequenceMatcher(None, normalized_phrase, _normalize(candidate)).ratio()
                    if score > best_score:
                        best_score = score
                        best_algorithm = algorithm
                        best_branch_id = branch_id
                        best_step_index = None

                for step_idx, step in enumerate(branch.get("steps", [])):
                    if isinstance(step, str):
                        step_candidates = [step]
                    else:
                        step_candidates = [step.get("text", "")] + step.get("aliases", [])
                    for candidate in step_candidates:
                        if not candidate:
                            continue
                        score = SequenceMatcher(None, normalized_phrase, _normalize(candidate)).ratio()
                        if score > best_score:
                            best_score = score
                            best_algorithm = algorithm
                            best_branch_id = branch_id
                            best_step_index = step_idx

        if best_score < self.minimum_score:
            return IntentMatch(None, best_score, phrase)
        return IntentMatch(best_algorithm, best_score, phrase, best_branch_id, best_step_index)


class DoseCalculator:
    def __init__(self, settings_store: SettingsStore, guideline_store: DrugGuidelineStore):
        self.settings_store = settings_store
        self.guideline_store = guideline_store

    def calculate(self, mg_per_kg: float, weight_kg: Optional[float] = None) -> Dict[str, Any]:
        settings = self.settings_store.load()
        calc = settings["calculator"]
        effective_weight = weight_kg if weight_kg is not None else float(calc["default_weight_kg"])
        max_dose = float(calc["max_single_dose_mg"])
        rounding = float(calc["rounding_step_mg"])

        raw_dose = mg_per_kg * effective_weight
        capped_dose = min(raw_dose, max_dose)
        rounded_dose = round(capped_dose / rounding) * rounding if rounding > 0 else capped_dose

        return {
            "mg_per_kg": mg_per_kg,
            "weight_kg": effective_weight,
            "raw_dose_mg": round(raw_dose, 2),
            "capped_dose_mg": round(capped_dose, 2),
            "rounded_dose_mg": round(rounded_dose, 2),
            "max_single_dose_mg": max_dose,
            "rounding_step_mg": rounding,
            "note": "Deterministic calculation only. Verify with approved local protocol.",
        }

    def calculate_for_drug(
        self,
        drug_id: str,
        weight_kg: Optional[float],
        age_group: Optional[str],
        route: Optional[str],
        context: Optional[str],
    ) -> Dict[str, Any]:
        settings = self.settings_store.load()
        calc = settings["calculator"]
        effective_weight = weight_kg if weight_kg is not None else float(calc["default_weight_kg"])

        if effective_weight <= 0:
            raise ValueError("Weight must be greater than zero")

        drug, rule = self.guideline_store.find_matching_rule(
            drug_id=drug_id,
            age_group=age_group,
            route=route,
            context=context,
        )
        if drug is None:
            raise ValueError("Drug not found in local dosing guidelines")
        if rule is None:
            raise ValueError("No matching dosing rule for provided age group/route/context")

        mg_per_kg = float(rule["mg_per_kg"])
        max_dose = float(rule.get("max_single_dose_mg", calc["max_single_dose_mg"]))
        rounding = float(rule.get("rounding_step_mg", calc["rounding_step_mg"]))

        raw_dose = mg_per_kg * effective_weight
        capped_dose = min(raw_dose, max_dose)
        rounded_dose = round(capped_dose / rounding) * rounding if rounding > 0 else capped_dose

        return {
            "drug_id": str(drug.get("id", "")),
            "drug_name": str(drug.get("name", "")),
            "rule_id": str(rule.get("id", "")),
            "rule_label": str(rule.get("label", "")),
            "age_group": str(rule.get("age_group", "")) or "all",
            "route": str(rule.get("route", "")) or "any",
            "context": str(rule.get("context", "")) or "any",
            "mg_per_kg": mg_per_kg,
            "weight_kg": effective_weight,
            "raw_dose_mg": round(raw_dose, 3),
            "capped_dose_mg": round(capped_dose, 3),
            "rounded_dose_mg": round(rounded_dose, 3),
            "max_single_dose_mg": max_dose,
            "rounding_step_mg": rounding,
            "note": "Reference support only. Verify against approved local protocol.",
        }


class VoicePipeline:
    def __init__(self, settings_store: SettingsStore):
        self.settings_store = settings_store
        self._python_whisper_model: Any = None
        self._python_whisper_model_name = ""

    def listen_for_wake_word(self) -> Tuple[bool, str]:
        settings = self.settings_store.load()
        assistant = settings["assistant"]
        if not assistant["wake_word_enabled"]:
            return False, "Wake word disabled"

        if not assistant.get("porcupine_access_key", "").strip():
            return False, "Missing Porcupine access key"

        keyword_path = assistant.get("wake_word_keyword_path", "").strip()
        if keyword_path and not (BASE_DIR / keyword_path).exists() and not Path(keyword_path).exists():
            return False, "Wake word keyword file path does not exist"

        porcupine = None
        try:
            import pvporcupine
            from pvrecorder import PvRecorder

            _ = PvRecorder

            sensitivity = float(assistant.get("wake_word_sensitivity", 0.5))
            access_key = assistant.get("porcupine_access_key", "").strip()
            if keyword_path:
                keyword_file = Path(keyword_path)
                if not keyword_file.is_absolute():
                    keyword_file = BASE_DIR / keyword_file
                porcupine = pvporcupine.create(
                    access_key=access_key,
                    keyword_paths=[str(keyword_file.resolve())],
                    sensitivities=[sensitivity],
                )
            else:
                porcupine = pvporcupine.create(
                    access_key=access_key,
                    keywords=["porcupine"],
                    sensitivities=[sensitivity],
                )

            return True, "Porcupine and recorder available"
        except Exception as ex:
            return False, f"Wake word setup failed: {ex}"
        finally:
            if porcupine is not None:
                try:
                    porcupine.delete()
                except Exception:
                    pass

    def transcribe_with_whisper(self, audio: Any) -> Tuple[bool, str]:
        from faster_whisper import WhisperModel

        settings = self.settings_store.load()
        model_name = settings["stt"].get("model", "small.en").strip() or "small.en"

        try:
            if self._python_whisper_model is None or self._python_whisper_model_name != model_name:
                try:
                    self._python_whisper_model = WhisperModel(
                        model_name, device="cpu", compute_type="int8", local_files_only=True
                    )
                except Exception:
                    self._python_whisper_model = WhisperModel(model_name, device="cpu", compute_type="int8")
                self._python_whisper_model_name = model_name

            segments, _ = self._python_whisper_model.transcribe(
                audio,
                language="en",
                temperature=0,
                condition_on_previous_text=False,
                without_timestamps=True,
            )
            transcript = " ".join(s.text for s in segments).strip()
            if not transcript:
                return False, "Whisper returned no text"
            return True, transcript
        except Exception as ex:
            return False, f"Whisper transcription failed: {ex}"


class VoiceAssistantService:
    def __init__(
        self,
        settings_store: SettingsStore,
        algorithm_store: AlgorithmStore,
        intent_matcher: IntentMatcher,
        voice_pipeline: VoicePipeline,
    ):
        self.settings_store = settings_store
        self.algorithm_store = algorithm_store
        self.intent_matcher = intent_matcher
        self.voice_pipeline = voice_pipeline
        self._thread: Optional[threading.Thread] = None
        self._stop_event = threading.Event()
        self._state_lock = threading.Lock()
        self._running = False
        self._last_event: Dict[str, Any] = {"event_id": 0, "type": "idle", "message": "No events yet"}
        self._event_id = 0
        self._conversation: Dict[str, Any] = {"state": "idle"}

    def start(self) -> Tuple[bool, str]:
        ready, message = self.voice_pipeline.listen_for_wake_word()
        if not ready:
            return False, message

        with self._state_lock:
            if self._running:
                return True, "Listener already running"
            self._stop_event.clear()
            self._thread = threading.Thread(target=self._run_loop, daemon=True)
            self._running = True
            self._thread.start()

        self._append_event({"type": "listener_started", "message": "Voice listener started"})
        _append_log("voice_listener_started")
        return True, "Voice listener started"

    def stop(self) -> Tuple[bool, str]:
        with self._state_lock:
            if not self._running:
                return True, "Listener already stopped"
            self._stop_event.set()
            thread = self._thread

        if thread is not None:
            thread.join(timeout=2.0)

        with self._state_lock:
            self._running = False
            self._conversation = {"state": "idle"}

        self._append_event({"type": "listener_stopped", "message": "Voice listener stopped"})
        _append_log("voice_listener_stopped")
        return True, "Voice listener stopped"

    def is_running(self) -> bool:
        with self._state_lock:
            return self._running

    def get_last_event(self) -> Dict[str, Any]:
        with self._state_lock:
            return dict(self._last_event)

    def get_status(self) -> Dict[str, Any]:
        ready, readiness_message = self.voice_pipeline.listen_for_wake_word()
        with self._state_lock:
            conversation = dict(self._conversation)
        return {
            "running": self.is_running(),
            "ready": ready,
            "readiness_message": readiness_message,
            "last_event": self.get_last_event(),
            "conversation": conversation,
        }

    def submit_clarification(self, answer: str) -> Tuple[bool, str]:
        parsed_audience = _extract_audience(answer)
        pending_algorithm_id = ""
        pending_algorithm_title = ""

        with self._state_lock:
            if self._conversation.get("state") != "awaiting_audience":
                return False, "No pending clarification"

            if parsed_audience is None:
                return False, "Please answer with Adult or Child"

            pending_algorithm_id = str(self._conversation.get("algorithm_id", ""))
            pending_algorithm_title = str(self._conversation.get("algorithm_title", ""))
            self._conversation = {"state": "idle"}

        self._append_event(
            {
                "type": "intent_matched",
                "message": "Algorithm matched after clarification",
                "algorithm_id": pending_algorithm_id,
                "algorithm_title": pending_algorithm_title,
                "audience": parsed_audience,
                "redirect": f"/algorithm/{pending_algorithm_id}?audience={parsed_audience}",
            }
        )
        _append_log(
            f"clarification_resolved id={pending_algorithm_id} audience={parsed_audience} source=api"
        )
        return True, "Clarification accepted"

    def _requires_audience_clarification(self, algorithm: Dict[str, Any]) -> bool:
        if bool(algorithm.get("requires_audience", False)):
            return True

        for media_item in algorithm.get("media", []):
            audience = _normalize_optional(str(media_item.get("audience", "")))
            if audience in {"adult", "child"}:
                return True
        return False

    def _append_event(self, event: Dict[str, Any]) -> None:
        with self._state_lock:
            self._event_id += 1
            merged = {
                "event_id": self._event_id,
                "timestamp": datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
            }
            merged.update(event)
            self._last_event = merged

    def _resolve_path(self, value: str) -> str:
        candidate = Path(value)
        if candidate.is_absolute():
            return str(candidate)
        return str((BASE_DIR / candidate).resolve())

    def _capture_utterance(self, recorder: Any, sample_rate: int, seconds: float) -> Any:
        import numpy as np
        frames_needed = max(1, int((seconds * sample_rate) / recorder.frame_length))
        frames = []
        for _ in range(frames_needed):
            if self._stop_event.is_set():
                break
            frames.append(recorder.read())
        return np.array(frames, dtype=np.int16).flatten().astype(np.float32) / 32768.0

    def _run_loop(self) -> None:
        porcupine = None
        recorder = None
        try:
            import pvporcupine
            from pvrecorder import PvRecorder

            settings = self.settings_store.load()
            assistant = settings["assistant"]
            keyword_path = assistant.get("wake_word_keyword_path", "").strip()
            sensitivity = float(assistant.get("wake_word_sensitivity", 0.5))
            access_key = assistant.get("porcupine_access_key", "").strip()
            utterance_seconds = float(assistant.get("utterance_seconds", 4.0))

            if keyword_path:
                resolved_keyword_path = self._resolve_path(keyword_path)
                porcupine = pvporcupine.create(
                    access_key=access_key,
                    keyword_paths=[resolved_keyword_path],
                    sensitivities=[sensitivity],
                )
            else:
                porcupine = pvporcupine.create(
                    access_key=access_key,
                    keywords=["porcupine"],
                    sensitivities=[sensitivity],
                )

            recorder = PvRecorder(device_index=-1, frame_length=porcupine.frame_length)
            recorder.start()

            while not self._stop_event.is_set():
                pcm = recorder.read()
                keyword_index = porcupine.process(pcm)
                if keyword_index < 0:
                    continue

                _append_log("wake_word_detected")
                self._append_event({"type": "wake_detected", "message": "Wake word detected"})

                self._append_event({"type": "state_change", "state": "listening", "message": "Listening"})
                audio = self._capture_utterance(recorder, porcupine.sample_rate, utterance_seconds)

                self._append_event({"type": "state_change", "state": "processing", "message": "Processing"})
                ok, transcript = self.voice_pipeline.transcribe_with_whisper(audio)
                if not ok:
                    self._append_event({"type": "transcription_error", "message": transcript})
                    _append_log(f"transcription_error error={transcript!r}")
                    self._append_event({"type": "state_change", "state": "idle", "message": "Idle"})
                    continue

                transcript = transcript.strip()
                self._append_event({"type": "transcribed", "message": "Utterance transcribed", "transcript": transcript})
                _append_log(f"transcribed text={transcript!r}")

                nav_action = _classify_nav_command(transcript)
                if nav_action:
                    if nav_action == "home":
                        with self._state_lock:
                            self._conversation = {"state": "idle"}
                    self._append_event({
                        "type": "navigate",
                        "action": nav_action,
                        "transcript": transcript,
                        "message": f"Navigate: {nav_action}",
                    })
                    _append_log(f"navigate action={nav_action} transcript={transcript!r}")
                    continue

                parsed_audience = _extract_audience(transcript)
                pending_algorithm_id = ""
                pending_algorithm_title = ""
                is_waiting_for_audience = False

                with self._state_lock:
                    is_waiting_for_audience = self._conversation.get("state") == "awaiting_audience"
                    if is_waiting_for_audience:
                        pending_algorithm_id = str(self._conversation.get("algorithm_id", ""))
                        pending_algorithm_title = str(self._conversation.get("algorithm_title", ""))

                if is_waiting_for_audience:
                    if parsed_audience is None:
                        self._append_event(
                            {
                                "type": "clarification_unmatched",
                                "message": "Please answer Adult or Child.",
                                "transcript": transcript,
                                "question": "Adult or Child?",
                                "options": ["adult", "child"],
                            }
                        )
                        _append_log(f"clarification_unmatched transcript={transcript!r}")
                        continue

                    with self._state_lock:
                        self._conversation = {"state": "idle"}

                    self._append_event(
                        {
                            "type": "intent_matched",
                            "message": "Algorithm matched after clarification",
                            "transcript": transcript,
                            "algorithm_id": pending_algorithm_id,
                            "algorithm_title": pending_algorithm_title,
                            "audience": parsed_audience,
                            "redirect": f"/algorithm/{pending_algorithm_id}?audience={parsed_audience}",
                        }
                    )
                    _append_log(
                        f"clarification_resolved id={pending_algorithm_id} audience={parsed_audience} source=voice"
                    )
                    continue

                algorithms = self.algorithm_store.list_algorithms()
                match = self.intent_matcher.match(transcript, algorithms)
                if match.algorithm is None:
                    self._append_event(
                        {
                            "type": "intent_unmatched",
                            "message": "Unable to confirm request, please repeat.",
                            "transcript": transcript,
                            "score": round(match.score, 3),
                        }
                    )
                    _append_log(f"intent_unmatched transcript={transcript!r} score={match.score:.2f}")
                    continue

                if self._requires_audience_clarification(match.algorithm) and parsed_audience is None:
                    with self._state_lock:
                        self._conversation = {
                            "state": "awaiting_audience",
                            "algorithm_id": match.algorithm["id"],
                            "algorithm_title": match.algorithm["title"],
                            "asked_at": datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
                        }

                    self._append_event(
                        {
                            "type": "clarification_requested",
                            "message": "Adult or Child?",
                            "algorithm_id": match.algorithm["id"],
                            "algorithm_title": match.algorithm["title"],
                            "question": "Adult or Child?",
                            "options": ["adult", "child"],
                            "transcript": transcript,
                            "score": round(match.score, 3),
                        }
                    )
                    _append_log(f"clarification_requested id={match.algorithm['id']}")
                    continue

                branch_suffix = f"&branch={match.branch_id}" if match.branch_id else ""
                step_suffix = f"&step={match.step_index}" if match.step_index is not None else ""
                if parsed_audience is None:
                    base = f"/algorithm/{match.algorithm['id']}"
                    qs = (branch_suffix + step_suffix).lstrip("&")
                    redirect_url = f"{base}?{qs}" if qs else base
                else:
                    redirect_url = f"/algorithm/{match.algorithm['id']}?audience={parsed_audience}{branch_suffix}{step_suffix}"
                event = {
                    "type": "intent_matched",
                    "message": "Algorithm matched",
                    "transcript": transcript,
                    "score": round(match.score, 3),
                    "algorithm_id": match.algorithm["id"],
                    "algorithm_title": match.algorithm["title"],
                    "branch_id": match.branch_id,
                    "step_index": match.step_index,
                    "redirect": redirect_url,
                }
                if parsed_audience is not None:
                    event["audience"] = parsed_audience
                self._append_event(event)
                _append_log(f"intent_matched id={match.algorithm['id']} score={match.score:.2f}")
        except Exception as ex:
            self._append_event({"type": "listener_error", "message": str(ex)})
            _append_log(f"listener_error error={str(ex)!r}")
        finally:
            if recorder is not None:
                try:
                    recorder.stop()
                    recorder.delete()
                except Exception:
                    pass
            if porcupine is not None:
                try:
                    porcupine.delete()
                except Exception:
                    pass
            with self._state_lock:
                self._running = False


def _deep_update(target: Dict[str, Any], source: Dict[str, Any]) -> None:
    for key, value in source.items():
        if key in target and isinstance(target[key], dict) and isinstance(value, dict):
            _deep_update(target[key], value)
        else:
            target[key] = value


def _normalize(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9 ]", " ", text.lower())).strip()


_NAV_HOME_PHRASES = {
    "home", "go home", "main", "main menu", "main screen", "main page",
    "cancel", "abort", "stop", "quit", "exit", "end", "escape", "close",
    "reset", "restart", "start over", "start again", "begin again",
    "go back to start", "go to start",
    "never mind", "nevermind", "forget it", "forget that", "discard",
    "leave", "leave it", "not now", "dismiss",
}
_NAV_BACK_PHRASES = {
    "back", "go back", "back up",
    "undo", "reverse", "revert",
    "previous", "previous step", "last step", "last one", "prior", "before",
    "step back", "one back", "go previous", "return",
    "again", "repeat", "show again", "show that again", "replay",
}
_NAV_NEXT_PHRASES = {
    "next", "next step", "next one", "go next",
    "continue", "proceed", "go on", "carry on", "keep going", "move on",
    "forward", "advance", "go forward", "move forward",
    "ok", "okay", "yes", "yep", "got it", "understood", "confirm",
    "done", "finished", "complete", "ready", "show me",
}


def _classify_nav_command(text: str) -> Optional[str]:
    normalized = _normalize(text)
    if not normalized:
        return None

    def _matches(phrases: set) -> bool:
        for phrase in phrases:
            if " " in phrase:
                if normalized == phrase:
                    return True
            else:
                if re.search(r"(?<![a-z0-9])" + re.escape(phrase) + r"(?![a-z0-9])", normalized):
                    return True
        return False

    if _matches(_NAV_HOME_PHRASES):
        return "home"
    if _matches(_NAV_BACK_PHRASES):
        return "back"
    if _matches(_NAV_NEXT_PHRASES):
        return "next"
    return None


def _slugify(value: str) -> str:
    value = re.sub(r"[^a-zA-Z0-9]+", "-", value).strip("-").lower()
    return value or "algorithm"


def _normalize_optional(value: Optional[str]) -> Optional[str]:
    if value is None:
        return None
    cleaned = _normalize(value)
    return cleaned or None


def _extract_audience(text: str) -> Optional[str]:
    normalized = _normalize(text)
    if not normalized:
        return None
    if "adult" in normalized:
        return "adult"
    if (
        "child" in normalized
        or "children" in normalized
        or "paediatric" in normalized
        or "pediatric" in normalized
        or "kid" in normalized
    ):
        return "child"
    return None


def _rule_match_score(
    rule: Dict[str, Any],
    age_group: Optional[str],
    route: Optional[str],
    context: Optional[str],
) -> int:
    score = 0
    checks = [
        ("age_group", age_group),
        ("route", route),
        ("context", context),
    ]

    for key, actual in checks:
        expected = _normalize_optional(str(rule.get(key, "")))
        if expected in (None, "all", "any"):
            continue
        if actual is None:
            return -1
        if actual != expected:
            return -1
        score += 1

    return score


def _validate_algorithm_payload(payload: Dict[str, Any]) -> Tuple[bool, str]:
    required = ["id", "title", "version", "approved_on", "steps"]
    missing = [key for key in required if key not in payload]
    if missing:
        return False, f"Missing required fields: {', '.join(missing)}"

    has_branches = isinstance(payload.get("branches"), list) and bool(payload.get("branches"))
    if not isinstance(payload.get("steps"), list) or (not payload["steps"] and not has_branches):
        return False, "'steps' must be a non-empty array (or use 'branches' for branching algorithms)"

    media = payload.get("media")
    if media is not None:
        if not isinstance(media, list):
            return False, "'media' must be an array if provided"
        for index, item in enumerate(media):
            if not isinstance(item, dict):
                return False, f"media[{index}] must be an object"

            filename = secure_filename(str(item.get("filename", "")).strip())
            if not filename:
                return False, f"media[{index}].filename is required"

            extension = Path(filename).suffix.lower()
            if extension not in ALGORITHM_MEDIA_EXTENSIONS:
                return False, f"media[{index}].filename extension must be one of {sorted(ALGORITHM_MEDIA_EXTENSIONS)}"

            audience = _normalize_optional(str(item.get("audience", "all"))) or "all"
            if audience not in AGE_GROUP_OPTIONS:
                return False, f"media[{index}].audience must be one of {sorted(AGE_GROUP_OPTIONS)}"

    return True, "ok"


def _validate_drug_guidelines_payload(payload: Dict[str, Any]) -> Tuple[bool, str]:
    if not isinstance(payload, dict):
        return False, "Guideline payload must be a JSON object"

    drugs = payload.get("drugs")
    if not isinstance(drugs, list) or not drugs:
        return False, "'drugs' must be a non-empty array"

    for drug_index, drug in enumerate(drugs):
        if not isinstance(drug, dict):
            return False, f"drugs[{drug_index}] must be an object"

        drug_id = _slugify(str(drug.get("id", "")))
        if not drug_id:
            return False, f"drugs[{drug_index}].id is required"

        if not str(drug.get("name", "")).strip():
            return False, f"drugs[{drug_index}].name is required"

        rules = drug.get("rules")
        if not isinstance(rules, list) or not rules:
            return False, f"drugs[{drug_index}].rules must be a non-empty array"

        for rule_index, rule in enumerate(rules):
            if not isinstance(rule, dict):
                return False, f"drugs[{drug_index}].rules[{rule_index}] must be an object"

            if "mg_per_kg" not in rule:
                return False, f"drugs[{drug_index}].rules[{rule_index}].mg_per_kg is required"
            try:
                mg_per_kg = float(rule.get("mg_per_kg"))
            except (TypeError, ValueError):
                return False, f"drugs[{drug_index}].rules[{rule_index}].mg_per_kg must be numeric"

            if mg_per_kg <= 0:
                return False, f"drugs[{drug_index}].rules[{rule_index}].mg_per_kg must be greater than zero"

            for numeric_key in ["max_single_dose_mg", "rounding_step_mg"]:
                if numeric_key in rule and rule[numeric_key] is not None:
                    try:
                        float(rule[numeric_key])
                    except (TypeError, ValueError):
                        return False, f"drugs[{drug_index}].rules[{rule_index}].{numeric_key} must be numeric"

    return True, "ok"


def _algorithm_media_items(
    algorithm: Dict[str, Any],
    audience: Optional[str],
    media_algorithm_id: Optional[str] = None,
) -> List[Dict[str, Any]]:
    resolved_audience = _normalize_optional(audience)
    eff_algorithm_id = media_algorithm_id or str(algorithm.get("id", ""))
    items: List[Dict[str, Any]] = []
    for media_item in algorithm.get("media", []):
        if not isinstance(media_item, dict):
            continue

        filename = str(media_item.get("filename", "")).strip()
        if not filename or ".." in filename:
            continue

        extension = Path(filename).suffix.lower()
        if extension not in ALGORITHM_MEDIA_EXTENSIONS:
            continue

        media_audience = _normalize_optional(str(media_item.get("audience", "all"))) or "all"
        if resolved_audience in {"adult", "child"} and media_audience not in {"all", resolved_audience}:
            continue

        media_type = "pdf" if extension == ".pdf" else "image"
        items.append(
            {
                "filename": filename,
                "title": str(media_item.get("title", "")).strip() or filename,
                "audience": media_audience,
                "type": media_type,
                "url": url_for("algorithm_media", algorithm_id=eff_algorithm_id, filename=filename),
            }
        )

    return items


def _append_log(message: str) -> None:
    timestamp = datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
    with LOG_PATH.open("a", encoding="utf-8") as log_file:
        log_file.write(f"{timestamp} {message}\n")


_ensure_directories()


settings_store = SettingsStore(CONFIG_PATH)
algorithm_store = AlgorithmStore(ALGORITHM_DIR)
drug_guideline_store = DrugGuidelineStore(DRUG_GUIDELINES_PATH)
intent_matcher = IntentMatcher()
dose_calculator = DoseCalculator(settings_store, drug_guideline_store)
voice_pipeline = VoicePipeline(settings_store)

app = Flask(__name__)
voice_service = VoiceAssistantService(settings_store, algorithm_store, intent_matcher, voice_pipeline)


@app.route("/")
def index():
    settings = settings_store.load()
    algorithms = algorithm_store.list_algorithms()
    drugs = drug_guideline_store.list_drugs()
    return render_template("index.html", settings=settings, algorithms=algorithms, drugs=drugs)


@app.route("/settings", methods=["GET", "POST"])
def settings_page():
    current = settings_store.load()

    if request.method == "POST":
        try:
            current["assistant"]["wake_word_enabled"] = request.form.get("wake_word_enabled") == "on"
            current["assistant"]["wake_word_sensitivity"] = float(request.form.get("wake_word_sensitivity", "0.5"))
            current["assistant"]["wake_word_keyword_path"] = request.form.get("wake_word_keyword_path", "").strip()
            current["assistant"]["porcupine_access_key"] = request.form.get("porcupine_access_key", "").strip()
            current["assistant"]["utterance_seconds"] = float(request.form.get("utterance_seconds", "4"))
            current["assistant"]["auto_start_listener"] = request.form.get("auto_start_listener") == "on"

            current["stt"]["model"] = request.form.get("whisper_model", "small.en").strip()

            current["calculator"]["enabled"] = request.form.get("calculator_enabled") == "on"
            current["calculator"]["default_weight_kg"] = float(request.form.get("default_weight_kg", "70"))
            current["calculator"]["max_single_dose_mg"] = float(request.form.get("max_single_dose_mg", "1000"))
            current["calculator"]["rounding_step_mg"] = float(request.form.get("rounding_step_mg", "5"))
        except ValueError:
            return render_template("settings.html", settings=current, error="Invalid numeric input", algorithms=algorithm_store.list_algorithms())

        settings_store.save(current)
        _append_log("settings_updated")
        return redirect(url_for("settings_page"))

    return render_template("settings.html", settings=current, algorithms=algorithm_store.list_algorithms())


@app.route("/algorithms")
def list_algorithms():
    return jsonify(algorithm_store.list_algorithms())


@app.route("/algorithm/<algorithm_id>")
def algorithm_detail(algorithm_id: str):
    algorithm = algorithm_store.get_algorithm(algorithm_id)
    if algorithm is None:
        return jsonify({"error": "Algorithm not found"}), 404
    audience = _normalize_optional(request.args.get("audience", ""))
    branch_id = _normalize_optional(request.args.get("branch", ""))

    branches = algorithm.get("branches", [])
    active_branch: Optional[Dict[str, Any]] = None
    if branches and branch_id:
        for b in branches:
            if _slugify(str(b.get("id", ""))) == _slugify(branch_id):
                active_branch = b
                break

    media_items = _algorithm_media_items(algorithm, audience)

    current_step: Optional[Dict[str, Any]] = None
    step_index: int = 0
    total_steps: int = 0
    prev_url: Optional[str] = None
    next_url: Optional[str] = None
    if active_branch:
        raw_steps = active_branch.get("steps", [])
        filtered_steps: List[Any] = []
        for s in raw_steps:
            if isinstance(s, dict):
                step_audience = _normalize_optional(str(s.get("audience", "all"))) or "all"
                if audience in {"adult", "child"} and step_audience not in {"all", audience}:
                    continue
            filtered_steps.append(s)
        total_steps = len(filtered_steps)
        try:
            step_index = max(0, min(int(request.args.get("step", "0")), total_steps - 1))
        except (ValueError, TypeError):
            step_index = 0
        if filtered_steps:
            raw = filtered_steps[step_index]
            if isinstance(raw, str):
                current_step = {"text": raw, "media": None}
            else:
                media_filename = raw.get("media") or None
                img_url = None
                if media_filename and ".." not in media_filename:
                    img_url = url_for("algorithm_media", algorithm_id=algorithm_id, filename=media_filename)
                current_step = {"text": raw.get("text", ""), "media": img_url}

        def _step_url(idx: int) -> str:
            u = url_for("algorithm_detail", algorithm_id=algorithm_id, branch=active_branch["id"], step=idx)
            if audience:
                u += f"&audience={audience}"
            return u

        if step_index > 0:
            prev_url = _step_url(step_index - 1)
        if step_index < total_steps - 1:
            next_url = _step_url(step_index + 1)

    return render_template(
        "algorithm.html",
        algorithm=algorithm,
        audience=audience,
        media_items=media_items,
        branches=branches,
        active_branch=active_branch,
        current_step=current_step,
        step_index=step_index,
        total_steps=total_steps,
        prev_url=prev_url,
        next_url=next_url,
    )


@app.route("/algorithm/<algorithm_id>/media/<path:filename>")
def algorithm_media(algorithm_id: str, filename: str):
    safe_algorithm_id = _slugify(algorithm_id)
    asset_dir = (ALGORITHM_ASSETS_DIR / safe_algorithm_id).resolve()
    target = (asset_dir / filename).resolve()
    try:
        target.relative_to(asset_dir)
    except ValueError:
        return jsonify({"error": "Invalid path"}), 400

    extension = target.suffix.lower()
    if extension not in ALGORITHM_MEDIA_EXTENSIONS:
        return jsonify({"error": "Unsupported media file type"}), 400

    if not target.exists() or not target.is_file():
        return jsonify({"error": "Media file not found"}), 404

    return send_file(str(target))


@app.route("/algorithm-editor")
def algorithm_editor_new():
    return render_template("algorithm-editor.html", algorithm=None)


@app.route("/algorithm-editor/<algorithm_id>")
def algorithm_editor_edit(algorithm_id: str):
    safe_id = _slugify(algorithm_id)
    algorithm = algorithm_store.get_algorithm(safe_id)
    if algorithm is None:
        return redirect(url_for("algorithm_editor_new"))
    return render_template("algorithm-editor.html", algorithm=algorithm)


@app.route("/algorithm-manager")
def algorithm_manager():
    algorithms = algorithm_store.list_algorithms()
    return render_template("algorithm-manager.html", algorithms=algorithms)


@app.route("/api/algorithm/save", methods=["POST"])
def save_algorithm_api():
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return jsonify({"error": "JSON object body required"}), 400

    valid, message = _validate_algorithm_payload(payload)
    if not valid:
        return jsonify({"error": message}), 400

    slug = _slugify(str(payload.get("id", ""))) or _slugify(str(payload.get("title", "")))
    if not slug or slug == "algorithm":
        return jsonify({"error": "A valid id or title is required"}), 400

    payload["id"] = slug
    output_path = ALGORITHM_DIR / f"{slug}.json"
    output_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    _append_log(f"algorithm_saved id={slug}")
    return jsonify({"ok": True, "algorithm_id": slug})


@app.route("/api/algorithm/delete", methods=["POST"])
def delete_algorithm_api():
    payload = request.get_json(silent=True) or {}
    algorithm_id = _slugify(str(payload.get("algorithm_id", "")))
    if not algorithm_id or algorithm_id == "algorithm":
        return jsonify({"error": "algorithm_id is required"}), 400

    json_path = ALGORITHM_DIR / f"{algorithm_id}.json"
    if not json_path.exists():
        return jsonify({"error": "Algorithm not found"}), 404

    json_path.unlink()
    _append_log(f"algorithm_deleted id={algorithm_id}")
    return jsonify({"ok": True, "algorithm_id": algorithm_id})


@app.route("/api/upload/asset", methods=["POST"])
def upload_asset():
    """Upload an image to an algorithm's assets directory. Returns filename only; does not modify algorithm JSON."""
    algorithm_id = _slugify(str(request.form.get("algorithm_id", "")).strip())
    if not algorithm_id or algorithm_id == "algorithm":
        return jsonify({"error": "algorithm_id is required"}), 400

    uploaded = request.files.get("file")
    if uploaded is None or not uploaded.filename:
        return jsonify({"error": "No file uploaded"}), 400

    filename = secure_filename(uploaded.filename)
    extension = Path(filename).suffix.lower()
    if extension not in ALGORITHM_MEDIA_EXTENSIONS:
        return jsonify({"error": f"Media must be one of {sorted(ALGORITHM_MEDIA_EXTENSIONS)}"}), 400

    output_dir = ALGORITHM_ASSETS_DIR / algorithm_id
    output_dir.mkdir(parents=True, exist_ok=True)
    output_path = output_dir / filename
    uploaded.save(str(output_path))
    _append_log(f"asset_uploaded algorithm_id={algorithm_id} file={filename}")
    return jsonify({
        "ok": True,
        "filename": filename,
        "media_url": url_for("algorithm_media", algorithm_id=algorithm_id, filename=filename),
    })


@app.route("/api/resolve-intent", methods=["POST"])
def resolve_intent():
    payload = request.get_json(silent=True) or {}
    phrase = str(payload.get("phrase", ""))
    audience = _extract_audience(str(payload.get("audience", "")))
    algorithms = algorithm_store.list_algorithms()
    match = intent_matcher.match(phrase, algorithms)

    _append_log(f"intent phrase={phrase!r} score={match.score:.2f} id={(match.algorithm or {}).get('id', 'none')}")

    if match.algorithm is None:
        return jsonify(
            {
                "matched": False,
                "score": round(match.score, 3),
                "message": "Unable to confirm request, please repeat.",
            }
        )

    requires_audience = bool(match.algorithm.get("requires_audience", False))
    if not requires_audience:
        for media_item in match.algorithm.get("media", []):
            if not isinstance(media_item, dict):
                continue
            media_audience = _normalize_optional(str(media_item.get("audience", "")))
            if media_audience in {"adult", "child"}:
                requires_audience = True
                break

    if requires_audience and audience is None:
        return jsonify(
            {
                "matched": True,
                "score": round(match.score, 3),
                "algorithm_id": match.algorithm["id"],
                "algorithm_title": match.algorithm["title"],
                "clarification_required": True,
                "question": "Adult or Child?",
                "options": ["adult", "child"],
            }
        )

    redirect = url_for("algorithm_detail", algorithm_id=match.algorithm["id"])
    params: List[str] = []
    if audience is not None:
        params.append(f"audience={audience}")
    if match.branch_id:
        params.append(f"branch={match.branch_id}")
    if match.step_index is not None:
        params.append(f"step={match.step_index}")
    if params:
        redirect = f"{redirect}?{'&'.join(params)}"

    return jsonify(
        {
            "matched": True,
            "score": round(match.score, 3),
            "algorithm_id": match.algorithm["id"],
            "algorithm_title": match.algorithm["title"],
            "clarification_required": False,
            "audience": audience,
            "branch_id": match.branch_id,
            "step_index": match.step_index,
            "redirect": redirect,
        }
    )


@app.route("/api/calculate-dose", methods=["POST"])
def calculate_dose():
    settings = settings_store.load()
    if not settings["calculator"]["enabled"]:
        return jsonify({"error": "Calculator is disabled in settings"}), 400

    payload = request.get_json(silent=True) or {}
    if "drug_id" in payload:
        try:
            weight_kg = float(payload["weight_kg"]) if "weight_kg" in payload and payload["weight_kg"] not in (None, "") else None
            result = dose_calculator.calculate_for_drug(
                drug_id=str(payload["drug_id"]),
                weight_kg=weight_kg,
                age_group=payload.get("age_group"),
                route=payload.get("route"),
                context=payload.get("context"),
            )
        except (KeyError, ValueError, TypeError) as ex:
            return jsonify({"error": str(ex)}), 400
        _append_log(
            f"dose_calculated_drug drug={result['drug_id']} weight_kg={result['weight_kg']} age_group={result['age_group']}"
        )
        return jsonify(result)

    try:
        mg_per_kg = float(payload["mg_per_kg"])
        weight_kg = float(payload["weight_kg"]) if "weight_kg" in payload else None
        result = dose_calculator.calculate(mg_per_kg=mg_per_kg, weight_kg=weight_kg)
    except (KeyError, ValueError, TypeError):
        return jsonify({"error": "Provide either drug_id-based input or numeric mg_per_kg with optional weight_kg"}), 400

    _append_log(f"dose_calculated_generic mg_per_kg={mg_per_kg} weight_kg={result['weight_kg']}")
    return jsonify(result)


@app.route("/api/drug-guidelines")
def list_drug_guidelines():
    return jsonify({"drugs": drug_guideline_store.list_drugs()})


@app.route("/api/voice/status")
def voice_status():
    return jsonify(voice_service.get_status())


@app.route("/api/voice/start", methods=["POST"])
def voice_start():
    ok, message = voice_service.start()
    return jsonify({"ok": ok, "message": message}), (200 if ok else 400)


@app.route("/api/voice/stop", methods=["POST"])
def voice_stop():
    ok, message = voice_service.stop()
    return jsonify({"ok": ok, "message": message}), (200 if ok else 400)


@app.route("/api/voice/events")
def voice_events():
    since_event_id = int(request.args.get("since_event_id", "0"))
    last_event = voice_service.get_last_event()
    if int(last_event.get("event_id", 0)) <= since_event_id:
        return jsonify({"has_event": False, "last_event_id": since_event_id})
    return jsonify({"has_event": True, "event": last_event})


@app.route("/api/voice/clarify", methods=["POST"])
def voice_clarify():
    payload = request.get_json(silent=True) or {}
    answer = str(payload.get("answer", "")).strip()
    if not answer:
        return jsonify({"ok": False, "message": "Answer is required"}), 400

    ok, message = voice_service.submit_clarification(answer)
    return jsonify({"ok": ok, "message": message}), (200 if ok else 400)


@app.route("/api/upload/algorithm", methods=["POST"])
def upload_algorithm():
    uploaded = request.files.get("file")
    if uploaded is None or not uploaded.filename:
        return jsonify({"error": "No file uploaded"}), 400

    try:
        payload = json.loads(uploaded.read().decode("utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError):
        return jsonify({"error": "Algorithm file must be valid UTF-8 JSON"}), 400

    valid, message = _validate_algorithm_payload(payload)
    if not valid:
        return jsonify({"error": message}), 400

    payload["id"] = _slugify(str(payload["id"]))
    output_path = ALGORITHM_DIR / f"{payload['id']}.json"
    output_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    _append_log(f"algorithm_uploaded id={payload['id']}")
    return jsonify({"ok": True, "algorithm_id": payload["id"], "stored_path": str(output_path.relative_to(BASE_DIR))})


@app.route("/api/upload/algorithm-media", methods=["POST"])
def upload_algorithm_media():
    algorithm_id = _slugify(str(request.form.get("algorithm_id", "")).strip())
    if not algorithm_id:
        return jsonify({"error": "algorithm_id is required"}), 400

    algorithm = algorithm_store.get_algorithm(algorithm_id)
    if algorithm is None:
        return jsonify({"error": "Algorithm not found"}), 404

    uploaded = request.files.get("file")
    if uploaded is None or not uploaded.filename:
        return jsonify({"error": "No file uploaded"}), 400

    filename = secure_filename(uploaded.filename)
    extension = Path(filename).suffix.lower()
    if extension not in ALGORITHM_MEDIA_EXTENSIONS:
        return jsonify({"error": f"Media must be one of {sorted(ALGORITHM_MEDIA_EXTENSIONS)}"}), 400

    audience = _normalize_optional(str(request.form.get("audience", "all"))) or "all"
    if audience not in AGE_GROUP_OPTIONS:
        return jsonify({"error": "audience must be one of: adult, child, all"}), 400

    title = str(request.form.get("title", "")).strip() or filename

    output_dir = ALGORITHM_ASSETS_DIR / algorithm_id
    output_dir.mkdir(parents=True, exist_ok=True)
    output_path = output_dir / filename
    uploaded.save(str(output_path))

    media_items = algorithm.get("media", [])
    if not isinstance(media_items, list):
        media_items = []

    existing_index = -1
    for index, media_item in enumerate(media_items):
        if not isinstance(media_item, dict):
            continue
        if secure_filename(str(media_item.get("filename", ""))) == filename:
            existing_index = index
            break

    media_payload = {
        "filename": filename,
        "title": title,
        "audience": audience,
    }
    if existing_index >= 0:
        media_items[existing_index] = media_payload
    else:
        media_items.append(media_payload)

    algorithm["media"] = media_items
    output_algorithm_path = ALGORITHM_DIR / f"{algorithm_id}.json"
    output_algorithm_path.write_text(json.dumps(algorithm, indent=2), encoding="utf-8")

    _append_log(f"algorithm_media_uploaded id={algorithm_id} file={filename} audience={audience}")
    return jsonify(
        {
            "ok": True,
            "algorithm_id": algorithm_id,
            "stored_path": str(output_path.relative_to(BASE_DIR)),
            "media_url": url_for("algorithm_media", algorithm_id=algorithm_id, filename=filename),
        }
    )


@app.route("/api/upload/guidelines", methods=["POST"])
def upload_guidelines():
    uploaded = request.files.get("file")
    if uploaded is None or not uploaded.filename:
        return jsonify({"error": "No file uploaded"}), 400

    try:
        payload = json.loads(uploaded.read().decode("utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError):
        return jsonify({"error": "Guidelines file must be valid UTF-8 JSON"}), 400

    valid, message = _validate_drug_guidelines_payload(payload)
    if not valid:
        return jsonify({"error": message}), 400

    normalized = json.loads(json.dumps(payload))
    for drug in normalized.get("drugs", []):
        drug["id"] = _slugify(str(drug.get("id", "")))

    drug_guideline_store.save(normalized)
    _append_log("drug_guidelines_uploaded")
    return jsonify({"ok": True, "stored_path": str(DRUG_GUIDELINES_PATH.relative_to(BASE_DIR))})


@app.route("/api/upload/keyword", methods=["POST"])
def upload_keyword():
    uploaded = request.files.get("file")
    if uploaded is None or not uploaded.filename:
        return jsonify({"error": "No file uploaded"}), 400

    filename = secure_filename(uploaded.filename)
    extension = Path(filename).suffix.lower()
    if extension != ".ppn":
        return jsonify({"error": "Porcupine keyword file must be .ppn"}), 400

    output_path = KEYWORDS_DIR / filename
    uploaded.save(str(output_path))

    current = settings_store.load()
    current["assistant"]["wake_word_keyword_path"] = str(output_path.relative_to(BASE_DIR))
    settings_store.save(current)
    _append_log(f"keyword_uploaded file={filename}")

    return jsonify({"ok": True, "stored_path": current["assistant"]["wake_word_keyword_path"]})


if __name__ == "__main__":
    host = os.environ.get("DAVEASSIST_HOST", "127.0.0.1")
    port = int(os.environ.get("DAVEASSIST_PORT", "8000"))
    _append_log("assistant_started")

    startup_settings = settings_store.load()
    if startup_settings["assistant"].get("auto_start_listener", False):
        voice_service.start()

    app.run(host=host, port=port, debug=False)
