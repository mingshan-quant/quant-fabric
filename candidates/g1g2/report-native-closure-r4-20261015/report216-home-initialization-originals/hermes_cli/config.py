{
  "whole_source_sha256": "d8118b064bb442e10ce6a90e8e23c7f347b6ff532781febab206d9c652f3c7dd",
  "selected": [
    {
      "name": "ensure_hermes_home",
      "line_start": 573,
      "line_end": 587,
      "original_utf8": "def ensure_hermes_home():\n    \"\"\"Ensure the ~/.hermes directory skeleton exists with secure permissions.\n    Memoized per home path: this runs on EVERY ``load_config()`` and the ~14 mkdir/chmod syscalls\n    made repeated loads the dominant cost of hot read paths.\"\"\"\n    home = get_hermes_home()\n    key = str(home)\n\n    # Named profiles must be created explicitly. Check tombstones BEFORE the memo so a stale\n    # empty shell cannot skip the deleted-profile guard.\n    from hermes_constants import assert_named_profile_home_live\n    assert_named_profile_home_live(home)\n    if key in _HERMES_HOME_ENSURED and home.is_dir():\n        return\n    from hermes_cli.config_home import initialize_home\n    initialize_home(home, _HERMES_HOME_SUBDIRS, _HERMES_HOME_ENSURED)\n"
    }
  ]
}