# DaveAssist

DaveAssist is a local Flask app for voice-guided emergency algorithm support.
It listens for a wake word, transcribes a short utterance, resolves the intent against your algorithm library, and navigates the browser to the matched workflow.

All core runtime behavior is designed for local/offline use once dependencies and models are available.

## Quick Overview

1. Start the app.
2. Open the web UI in your browser.
3. Upload or create algorithms.
4. Configure wake word and voice settings.
5. Start listener and use voice or text intent testing.

## Requirements

- Python 3.10 or newer
- Windows microphone access
- Porcupine access key and .ppn keyword file for wake word detection

## Installation (Windows)

From the repository root:

```powershell
cd DaveAssist
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
```

## Configure Environment

Copy the example environment file and edit it:

```powershell
Copy-Item ..\.env.example ..\.env
```

Recommended values in .env:

```env
DAVEASSIST_PORCUPINE_ACCESS_KEY=your_key_here
DAVEASSIST_WAKE_WORD_KEYWORD_PATH=keywords\your_keyword.ppn
DAVEASSIST_STT_MODEL=small.en
DAVEASSIST_HOST=127.0.0.1
DAVEASSIST_PORT=8000
```

Notes:
- Environment variables override values stored in data/config/settings.json.
- A .ppn file can also be uploaded through the Settings page.
- The first Whisper transcription may download model files depending on your local cache state.

## Run

```powershell
cd DaveAssist
.\.venv\Scripts\Activate.ps1
python DaveAssist.py
```

Then open:

http://127.0.0.1:8000

## Upload and Use

### Option A: Upload Existing JSON

1. Open Settings.
2. Upload Algorithm JSON.
3. Optionally upload media and guidelines.
4. Return Home and test intent by text or voice.

### Option B: Create/Edit in the UI

1. Open Algorithm Manager.
2. Click New algorithm.
3. Fill title, id, aliases, and steps.
4. Upload assets from the editor.
5. Save and test from Home.

### Voice Flow

1. Configure Porcupine key and keyword.
2. Click Start listener.
3. Say wake word.
4. Speak algorithm name or alias.
5. If prompted, answer Adult or Child.

### Text Intent Test

Use the Intent test panel on Home to validate phrase matching without microphone input.

## Configuration Guide

Runtime settings are stored in data/config/settings.json.

Important sections:

- assistant
  - wake_word_enabled
  - wake_word_sensitivity
  - wake_word_keyword_path
  - porcupine_access_key
  - utterance_seconds
  - auto_start_listener
- stt
  - model
- calculator
  - enabled
  - default_weight_kg
  - max_single_dose_mg
  - rounding_step_mg

You can edit these through the Settings page.

## Algorithm JSON Structure

Minimum required fields:

```json
{
  "id": "cico-difficult-airway",
  "title": "CICO Difficult Airway",
  "version": "1.0",
  "approved_on": "2026-07-01",
  "steps": [
    "Declare emergency and call for help",
    "Proceed to front-of-neck access per local policy"
  ]
}
```

Common optional fields:

- aliases: phrase list for intent matching
- media: top-level images or PDFs
- branches: branching pathways
- requires_audience: force adult or child clarification

## Data and File Locations

- data/config/settings.json: app settings
- data/config/drug-guidelines.json: dose rules
- data/algorithms/*.json: algorithm definitions
- data/algorithms/assets/<algorithm_id>/: uploaded media
- data/logs/assistant.log: event log
- keywords/*.ppn: wake word models

## Main UI Routes

- / : home dashboard
- /settings : settings and upload actions
- /algorithm-manager : list/edit/delete algorithms
- /algorithm-editor : create algorithm
- /algorithm-editor/<algorithm_id> : edit existing algorithm

## Core API Routes

- POST /api/resolve-intent
- POST /api/calculate-dose
- GET /api/voice/status
- POST /api/voice/start
- POST /api/voice/stop
- GET /api/voice/events
- POST /api/voice/clarify
- POST /api/algorithm/save
- POST /api/algorithm/delete
- POST /api/upload/algorithm
- POST /api/upload/asset
- POST /api/upload/algorithm-media
- POST /api/upload/guidelines
- POST /api/upload/keyword

## Troubleshooting

- Listener will not start:
  - Check Porcupine key and .ppn path.
  - Confirm microphone permissions in Windows.
- Intent does not match:
  - Add clearer aliases to algorithm and branch/step content.
  - Test phrase first in Intent test panel.
- Media not showing:
  - Verify algorithm id and filename match stored asset path.
  - Re-upload from the editor to auto-fill references.

  ## Notes
  This is running in a workable state. It is however, quite rough. General notes
  - A system that, when showing something, you don't have to use the wakeword again to use navigation commands
  - More intuititive voice navigation
  - Porting to Raspberry pi and AI hat 2
  - POTENTIALLY(And that in caps because its risky) a live QnA system with generative AI. However, this requires building a very very effective RAG that runs on limited hardware, quite difficult to get right, lots of ways it can go wrong. Generative AI, after all, is generative, not deterministic. 
  - Porcupine wakeword can be free, create a non production account, download it very quickly and once your account is deleted, your wakeword will still work - no need to pay their fees.
  - In this code are the foundations for a drug calculation system, I never finished it, but it's quite simple.
  - As a general rule, I'd use the uploader for new 'algorithms'. It's just easier than trying to do it manually. Follow all naming conventions as are in the examples, it's quite specific.
