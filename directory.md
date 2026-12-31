NeuronestAI/
├── main.py                    REPLACE
├── ui.py                      REPLACE
├── database.py                REPLACE
├── logic.py                   REPLACE
├── communication.py           REPLACE (unchanged since 1.2)
├── scheduler.py               NEW
├── reschedule.py              NEW
├── ai_service.py              NEW
├── organize.py                NEW
├── insights.py                NEW
├── backup.py                  NEW
├── conftest.py                REPLACE
├── requirements.txt           KEEP YOURS (must include streamlit)
├── requirements-dev.txt       REPLACE (contains pytest)
├── README.md                  REPLACE
├── DEVELOPMENT_CHECKLIST.md   REPLACE
├── .env.example               KEEP (not used by the code)
├── .gitignore                 KEEP
├── .streamlit/                NEW (hidden folder)
│   └── config.toml
├── views/                     NEW folder, 16 files
│   ├── __init__.py
│   ├── ai_settings.py
│   ├── backup_view.py
│   ├── brain_dump.py
│   ├── breakdown.py
│   ├── dashboard.py
│   ├── focus.py
│   ├── insights.py
│   ├── planner.py
│   ├── reflection.py
│   ├── reschedule.py
│   ├── routines.py
│   ├── safety.py
│   ├── settings.py
│   ├── smart_planner.py
│   ├── social.py
│   └── steps_widget.py
├── tests/                     REPLACE folder, 11 files
│   ├── test_app.py
│   ├── test_app_phase2.py
│   ├── test_app_phase3.py
│   ├── test_database.py
│   ├── test_database_phase2.py
│   ├── test_database_phase3.py
│   ├── test_logic.py
│   ├── test_scheduler.py
│   ├── test_reschedule.py
│   ├── test_ai_service.py
│   ├── test_backup.py
│   └── test_insights.py
├── data/                      KEEP, your existing neuronest.db lives here
│   ├── neuronest.db
│   └── backups/               created automatically
└── .venv/                     KEEP