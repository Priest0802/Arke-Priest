#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-only
"""Static regression assertions for the disposable pilot only; not a Rust type/runtime proof."""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
APP = ROOT / "crates/app/src"


def source(relative):
    return (APP / relative).read_text(encoding="utf-8")


def body(text, name):
    start = re.search(r"(?m)^\s*(?:pub(?:\([^\n]*?\))?\s+)?(?:const\s+)?fn " + name + r"\s*\(", text)
    if start is None:
        raise AssertionError(name)
    rest = text[start.end():]
    stop = re.search(r"(?m)^\s*(?:pub(?:\([^\n]*?\))?\s+)?(?:const\s+)?fn \w+\s*\(", rest)
    return rest[:stop.start()] if stop else rest


class Boundary(unittest.TestCase):
    def gate_before(self, file, fn, operation):
        code = body(source(file), fn)
        self.assertIn("standalone_pilot::ACTIVE", code)
        self.assertIn(operation, code)
        self.assertLess(code.index("standalone_pilot::ACTIVE"), code.index(operation), (file, fn))

    def test_a_one_module_no_helper_admission_and_archive_constructor_default_only(self):
        lib = source("lib.rs")
        self.assertEqual(lib.count("mod standalone_pilot;"), 1)
        policy = source("standalone_pilot.rs")
        classify = body(policy, "classify_args")
        for flag in ("--thumb-host", "--video-host", "--shell-host", "--overlay-host", "--phone-host", "--pick-file"):
            self.assertNotIn(flag, classify)
        launch = body(lib, "run")
        self.assertLess(launch.index("permitted_package(data.as_deref())"), launch.index("paths::portable_dir()"))
        self.assertLess(launch.index("fixture_tree_plain()"), launch.index("paths::portable_dir()"))
        self.assertIn("files.local_only(standalone_pilot::allowed_fixture_path)", lib)
        self.assertLess(lib.index("let (files, shell) = if standalone_pilot::ACTIVE"), lib.index("remote_shell::start_archives("))
        self.assertIn("if !standalone_pilot::ACTIVE", body(lib, "app_main"))

    def test_b_canonical_root_and_whole_tree_path_gate(self):
        policy = source("standalone_pilot.rs")
        for fn in ("plain_local_ancestry", "plain_fixture_entry"):
            code = body(policy, fn)
            self.assertLess(code.index("symlink_metadata"), code.index("canonical_exact"))
        self.assertIn("plain_tree(&root)", body(policy, "allowed_fixture_path"))
        self.assertIn("same_fixture_path(&root, path)", body(policy, "fixture_item_path"))
        self.assertIn("plain_tree(&root)", body(policy, "fixture_item_path"))
        self.assertIn("directory_handle(&self.path)", policy)
        self.assertIn("self.identity", policy)
        self.assertIn("FILE_FLAG_OPEN_REPARSE_POINT", policy)
        self.assertIn("GetFileInformationByHandle", policy)
        self.assertIn("QueryDosDeviceW", policy)
        self.assertIn("seen > 1024", body(policy, "plain_tree"))
        self.assertIn("depth > 16", body(policy, "plain_tree"))
        routing = (ROOT / "crates/remote/src/routing.rs").read_text()
        for name in ("read_dir", "read_dir_until", "stat", "listed_name", "folds_case", "scan_sizes",
                     "scan_sizes_while", "archive_facts", "watch", "watch_tree", "watch_changes",
                     "read", "read_head", "read_link", "open", "open_sequential", "held_up", "give_up"):
            self.assertIn("if !self.allowed(", body(routing, name), name)
        self.assertIn("pilot::fixture_item_path", body(source("platform/windows.rs"), "pilot_file_op_allowed"))
        self.assertIn("pilot::fixture_item_path", body(source("platform/windows.rs"), "pilot_settled_allowed"))

    def test_c_backup_backdrop_archives_and_preview_closed(self):
        for file, fn, op in (
            ("workspace/settings_panel/backup.rs", "export_settings", "spawn_thread"),
            ("workspace/settings_panel/backup.rs", "import_settings", "spawn_thread"),
            ("workspace/settings_panel/backup.rs", "import_settings_from_menu", "self.open_settings"),
            ("workspace/settings_panel/backup.rs", "on_import_input", "input.read"),
            ("workspace/settings_panel/backup.rs", "backup_body", "crate::components::field"),
            ("workspace/settings_panel/reset.rs", "export_before_reset", "cx.emit"),
            ("workspace/settings_panel.rs", "browse", "crate::pick_file::pick_file"),
            ("workspace/settings_panel.rs", "picked", "match what"),
            ("workspace/settings_panel/appearance.rs", "on_image_input", "input.read"),
            ("workspace/settings_panel/appearance.rs", "sync_backdrop_thumb", "spawn_thread"),
            ("explorer/backdrop.rs", "load", "std::fs::read"),
            ("explorer/enter.rs", "place_through", "ArchivePath::find"),
            ("open_request.rs", "into_archive", "spawn_thread"),
            ("explorer/preview/load.rs", "load", "preview_kind"),
            ("explorer/preview/load.rs", "start_preview", "self.previewer"),
            ("thumb_host.rs", "run", "flume::unbounded"),
            ("thumb_host.rs", "exchange", "spawn()"),
            ("video_host.rs", "run", "precise_video_timer"),
            ("video_host.rs", "spawn", "host_command"),
            ("media.rs", "want", "self.open_frame"),
            ("media.rs", "want_side", "self.open_frame"),
        ):
            self.gate_before(file, fn, op)
        self.assertIn(".when(!crate::standalone_pilot::ACTIVE", source("workspace/settings_panel/reset.rs"))

    def test_d_no_native_open_or_reveal(self):
        for file, fn, op in (
            ("platform/windows.rs", "open", "ShellExecuteExW"),
            ("platform/windows.rs", "open_group", "open_together"),
            ("platform/windows.rs", "open_with_type_app", "open_with_invoke"),
            ("platform/windows.rs", "reveal_in_explorer", "takeover::reveal_in_explorer"),
            ("lib.rs", "hand_to_explorer", "open_request::hand_back"),
            ("platform/windows.rs", "open_in_explorer", "ShellExecuteExW"),
            ("explorer/selection.rs", "open_file_sorted", "open_packed"),
        ):
            code = body(source(file), fn)
            self.assertIn("standalone_pilot::ACTIVE", code)
            # Exact invocation strings are checked where applicable, not comments before signature.
            self.assertIn(op, code)
            self.assertLess(code.index("standalone_pilot::ACTIVE"), code.index(op), (file, fn))

    def test_e_os_clipboard_and_recycle_refusal(self):
        for fn, op in (("set_clipboard_files", "fileops::set_clipboard_files"),
                       ("clipboard_files", "fileops::clipboard_files"),
                       ("clear_clipboard_if", "fileops::clear_clipboard_if"),
                       ("clipboard_seq", "fileops::clipboard_seq"),
                       ("clipboard_has_files", "fileops::clipboard_has_files"),
                       ("before_quit", "fileops::render_clipboard_on_quit"),
                       ("before_background", "fileops::render_clipboard_in_background")):
            self.gate_before("platform/windows.rs", fn, op)
        self.assertIn("!*recycle", body(source("platform/windows.rs"), "pilot_file_op_allowed"))
        self.assertIn("Undo::Remove(_) => false", body(source("platform/windows.rs"), "pilot_undo_allowed"))
        self.gate_before("explorer/ops.rs", "delete_paths", "let recycle = recycle")
        self.gate_before("explorer/ops.rs", "paste_into", "paste_after_copying")
        self.assertIn("ole_effect: None", body(source("explorer/dnd.rs"), "decide"))


    def test_f_root_pin_requested_read_list_access_no_delete_share(self):
        policy = source("standalone_pilot.rs")
        handle = body(policy, "directory_handle")
        self.assertIn("access_mode(FILE_LIST_DIRECTORY.0)", handle)
        self.assertIn("share_mode(FILE_SHARE_READ.0 | FILE_SHARE_WRITE.0)", handle)
        self.assertNotIn("access_mode(0)", handle)
        self.assertNotIn("FILE_SHARE_DELETE", handle)
        self.assertIn("directory_handle(&path)?", policy)
        self.assertIn("directory_handle(&self.path)", policy)
        self.assertIn("== Some(self.identity)", policy)

    def test_g_composite_move_and_stale_history_refused_before_raw_io(self):
        for name, operation in (
            ("unmake_folder", "std::fs::remove_dir"),
            ("make_folder_again", "std::fs::create_dir"),
            ("remove_empty_starts", "std::fs::symlink_metadata"),
            ("move_into_new_folder", 'spawn_thread("move-to-new-folder"'),
            ("run_op", "self.job_env("),
        ):
            self.gate_before("explorer/ops.rs", name, operation)
        for name, take in (("undo_by_id", "UndoHistory::take"), ("redo_by_id", "RedoStack::take")):
            code = body(source("explorer/ops.rs"), name)
            self.assertIn("entry.id == id && entry.into_new.is_some()", code)
            self.assertLess(code.index("standalone_pilot::ACTIVE"), code.index(take))
            self.assertLess(code.index("entry.into_new.is_some()"), code.index(take))
            self.assertLess(code.index("return;"), code.index(take))
        self.assertIn("follow.into_new.is_some()", body(source("explorer/ops.rs"), "run_op"))
        self.assertIn("C::OpenWith(_) | C::MoveToNewFolder", body(source("explorer/menu/commands.rs"), "run_menu_command"))

    def test_h_stale_open_with_never_reaches_program_resolution_or_spawn(self):
        code = body(source("explorer/menu/commands.rs"), "run_menu_command")
        self.assertLess(code.index("standalone_pilot::ACTIVE"), code.index("self.run_tag_row"))
        arm = code[code.index("C::OpenWith(ix) =>"):]
        self.assertLess(arm.index("standalone_pilot::ACTIVE"), arm.index("open_with_list"))
        self.assertLess(arm.index("standalone_pilot::ACTIVE"), arm.index("std::process::Command::new"))
        self.assertLess(arm.index("return;"), arm.index("open_with_list"))

    def test_i_tree_entry_type_query_error_fails_closed(self):
        code = body(source("standalone_pilot.rs"), "plain_tree")
        self.assertRegex(code, r"let Ok\(kind\) = entry\.file_type\(\) else \{\s*return false;\s*\};")
        self.assertNotIn("entry.file_type().is_ok_and", code)
        self.assertIn("else if !kind.is_file()", code)


if __name__ == "__main__":
    unittest.main()
