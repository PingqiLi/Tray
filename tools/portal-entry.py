#!/usr/bin/env python3
"""Tray-only entry point; shared adapters opt into no additional endpoints."""
import importlib.util
from pathlib import Path
from portal_status import PortalStatus

spec = importlib.util.spec_from_file_location('personal_access', Path(__file__).with_name('access-runtime.py'))
access = importlib.util.module_from_spec(spec)
spec.loader.exec_module(access)

if __name__ == '__main__':
    monitor = PortalStatus()
    access.main(handler_factory=lambda config: access.handler(config, portal_status=monitor.snapshot))
