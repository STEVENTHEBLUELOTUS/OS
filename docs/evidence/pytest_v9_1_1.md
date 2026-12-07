# Edon test summary (2026-12-07T07:47:04+00:00)

**32 passed, 0 failed, 0 errors, 0 skipped** in 0.886 s (exit 0)

| Test | Status |
|---|---|
| `tests.test_edon_studio_v91::test_glb_round_trip_positions_and_indices` | passed |
| `tests.test_edon_studio_v91::test_normals_are_unit_length` | passed |
| `tests.test_edon_studio_v91::test_bad_3mf_raises_instead_of_placeholder_box[not a zip]` | passed |
| `tests.test_edon_studio_v91::test_bad_3mf_raises_instead_of_placeholder_box[]` | passed |
| `tests.test_edon_studio_v91::test_bad_3mf_raises_instead_of_placeholder_box[PK\x03\x04garbage]` | passed |
| `tests.test_edon_studio_v91::test_3mf_without_model_or_geometry_raises` | passed |
| `tests.test_edon_studio_v91::test_3mf_index_out_of_range_raises` | passed |
| `tests.test_edon_studio_v91::test_multi_object_indices_are_offset_per_mesh` | passed |
| `tests.test_edon_studio_v91::test_units_and_axes_to_gltf_metres_y_up` | passed |
| `tests.test_edon_studio_v91::test_target_height_scales_uniformly` | passed |
| `tests.test_edon_studio_v91::test_unknown_unit_raises` | passed |
| `tests.test_edon_studio_v91::test_fbx_has_geometry_model_and_connections` | passed |
| `tests.test_edon_studio_v91::test_obj_counts` | passed |
| `tests.test_edon_studio_v91::test_khronos_validator_reports_zero_errors` | passed |
| `tests.test_edon_studio_v91::test_threejs_fbxloader_reads_our_fbx` | passed |
| `tests.test_edon_studio_v91::test_discovery_unwraps_bundles_and_measures_glb` | passed |
| `tests.test_edon_studio_v91::test_read_asset_bytes_returns_real_inner_model` | passed |
| `tests.test_edon_studio_v91::test_build_pack_converts_3mf_and_excludes_originals_by_default` | passed |
| `tests.test_edon_studio_v91::test_include_originals_dedupes_names` | passed |
| `tests.test_edon_studio_v91::test_unique_arcname` | passed |
| `tests.test_edon_studio_v91::test_hud_has_real_urls_and_escapes_labels` | passed |
| `tests.test_edon_studio_v91::test_hud_server_streams_nested_fbx_and_converted_3mf` | passed |
| `tests.test_edon_studio_v91::test_ual65_has_65_unique_bones` | passed |
| `tests.test_runner::test_draft_glb_header_bug_reproduced_and_runner_measures_real_counts` | passed |
| `tests.test_runner::test_audit_unwraps_bundles_and_does_not_certify_unmeasured_fbx` | passed |
| `tests.test_runner::test_empty_scan_is_not_certified` | passed |
| `tests.test_runner::test_audit_budget_over_ceiling_exits_3` | passed |
| `tests.test_runner::test_convert_writes_three_formats_at_target_height` | passed |
| `tests.test_runner::test_convert_bad_file_fails_cleanly` | passed |
| `tests.test_runner::test_package_uses_real_packager_options_and_writes_manifest` | passed |
| `tests.test_runner::test_parse_junit_counts` | passed |
| `tests.test_runner::test_shell_wrapper_forwards_arguments` | passed |
