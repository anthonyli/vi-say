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
        'test_city_route_legs', 'test_city_starlight', 'test_city_live',
        'test_city_atlas', 'test_city_streets', 'test_city_blocks', 'test_city_lighting',
        'test_city_kit', 'test_city_start', 'test_city_direction', 'test_city_direct',
        'test_city_gate', 'test_city_bun', 'test_city_traffic', 'test_city_extract',
        'test_city_quality', 'test_city_quality_regions', 'test_city_portable_quality',
        'test_city_tower', 'test_city_bridge', 'test_city_wheel', 'test_city_ferry',
        'test_city_live_glb', 'test_city_export', 'test_city_flicker', 'test_city_model', 'test_preview_versions',
        'test_archive_project',
    )
    return loader.loadTestsFromNames([f'{__package__}.{name}' for name in modules])
