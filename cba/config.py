"""
Configuration management for Customer-Base Audit pipeline.
"""

import os
from pathlib import Path
from typing import Any, Dict

import yaml


class AuditConfig:
    """Load and manage audit configuration from YAML file."""

    def __init__(self, config_path: str):
        """Load configuration from YAML file."""
        self.config_path = Path(config_path)

        if not self.config_path.exists():
            raise FileNotFoundError(f"Config file not found: {config_path}")

        with open(self.config_path, 'r') as f:
            self._config = yaml.safe_load(f)

        # Substitute environment variables
        self._substitute_env_vars(self._config)

    def _substitute_env_vars(self, obj: Any) -> Any:
        """Recursively substitute ${ENV_VAR} patterns with environment variables."""
        if isinstance(obj, dict):
            return {k: self._substitute_env_vars(v) for k, v in obj.items()}
        elif isinstance(obj, list):
            return [self._substitute_env_vars(item) for item in obj]
        elif isinstance(obj, str) and obj.startswith('${') and obj.endswith('}'):
            env_var = obj[2:-1]
            return os.getenv(env_var, obj)
        return obj

    def get(self, key_path: str, default: Any = None) -> Any:
        """
        Get a config value using dot notation.

        Examples:
            config.get('database.engine')  # Returns 'duckdb'
            config.get('time.analysis_start')  # Returns '2019-01-01'
        """
        keys = key_path.split('.')
        value = self._config

        for key in keys:
            if isinstance(value, dict) and key in value:
                value = value[key]
            else:
                return default

        return value

    def __getitem__(self, key: str) -> Any:
        """Direct access to top-level config sections."""
        return self._config[key]

    def to_dict(self) -> Dict:
        """Return the full configuration as a dictionary."""
        return self._config.copy()
