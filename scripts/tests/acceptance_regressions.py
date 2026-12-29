# Copyright 2026 Anthony Li
# SPDX-License-Identifier: Apache-2.0
"""Run the acceptance regressions without rendering a full city episode.

    python -m unittest -v -b scripts.tests.acceptance_regressions

Keep fixtures in the owning test modules so normal discovery runs them too.
"""


def load_tests(loader, tests, pattern):
    modules = (
        'test_preflight', 'test_recorded_story', 'test_recorded_audio_edges',
        'test_recorded_edit', 'test_recorded_cli', 'test_exported_audio',
        'test_align_captions', 'test_render_captions', 'test_local_voice_segments',
        'test_delivery', 'test_delivery_scope', 'test_revision_delivery',
        'test_city_route_legs', 'test_city_starlight', 'test_preview_versions',
        'test_archive_project',
    )
    return loader.loadTestsFromNames([f'{__package__}.{name}' for name in modules])
