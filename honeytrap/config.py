import os
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

@dataclass
class Config:
    data_dir: Path = field(default_factory=lambda: Path(os.getenv('HONEYTRAP_DATA', str(ROOT / 'data'))))
    host: str = field(default_factory=lambda: os.getenv('HONEYTRAP_HOST', '127.0.0.1'))
    port: int = field(default_factory=lambda: int(os.getenv('HONEYTRAP_PORT', '2222')))
    model: str = field(default_factory=lambda: os.getenv('OLLAMA_MODEL', 'qwen3:4b'))
    ollama_url: str = field(default_factory=lambda: os.getenv('OLLAMA_URL', 'http://127.0.0.1:11434'))
    ai_timeout: float = field(default_factory=lambda: float(os.getenv('OLLAMA_TIMEOUT', '20')))
    username: str = 'demo'
    password: str = field(default_factory=lambda: os.getenv('HONEYTRAP_PASSWORD', 'demo123'))

    @property
    def db_path(self):
        return self.data_dir / 'events.sqlite3'
