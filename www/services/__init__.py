"""App core: wires every service together. The UI only ever talks to this object."""
from __future__ import annotations

import logging

from .. import config
from ..storage import Database, Repository
from .ai import AIClient
from .custom import CustomQuizzes
from .economy import Economy
from .importer import Importer
from .pages import PageImages
from .profile import ProfileService
from .quiz import QuizService
from .study import StudyService
from .studypack import StudyPacks
from .tts import TTSService

log = logging.getLogger(__name__)


class Core:
    def __init__(self, db_path=None):
        config.ensure_dirs()
        self.db = Database(db_path or config.DB_PATH)
        self.repo = Repository(self.db)
        self.economy = Economy(self.repo)
        self.importer = Importer(self.repo)
        self.ai = AIClient(self.repo.get_setting("model", config.DEFAULT_MODEL))
        self.study = StudyService(self.repo, self.ai)
        self.pages = PageImages(self.repo)
        self.quiz = QuizService(self.repo)
        self.custom = CustomQuizzes(self.repo)
        self.tts = TTSService()
        self.tts.voice = self.repo.get_setting("voice", config.DEFAULT_VOICE)
        self.tts.speed = float(self.repo.get_setting("speed", "1.0"))
        self.packs = StudyPacks(self.repo, self.economy)
        self.profile = ProfileService(self.repo, self.economy)
        self.network = None  # created by the UI, which supplies the UI-thread callback

    def close(self) -> None:
        try:
            self.tts.stop()
        except Exception:  # noqa: BLE001
            pass
        if self.network:
            try:
                self.network.stop()
            except Exception:  # noqa: BLE001
                pass
        self.db.close()
