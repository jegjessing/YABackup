from yabackup.restic import parser

SNAPSHOTS = (
    '[{"time":"2026-12-09T10:18:12.217316624+01:00","tree":"t","paths":["/src"],'
    '"hostname":"h","username":"u","tags":["yabackup-job:j1","laptop"],'
    '"id":"b1737d52aaaa","short_id":"b1737d52"},'
    '{"time":"2026-12-10T10:18:12Z","paths":["/src"],"id":"c2","short_id":"c2"}]'
)


def test_parse_status_and_summary():
    status = parser.parse_event(
        '{"message_type":"status","percent_done":0.5,"total_files":4,"files_done":2,'
        '"total_bytes":100,"bytes_done":50,"seconds_remaining":3,"current_files":["/a"]}'
    )
    assert isinstance(status, parser.Progress)
    assert status.percent_done == 0.5 and status.current_files == ["/a"]
    summary = parser.parse_event('{"message_type":"summary","snapshot_id":"abc"}')
    assert isinstance(summary, parser.Summary) and summary.snapshot_id == "abc"


def test_parse_errors_and_text():
    error = parser.parse_event(
        '{"message_type":"error","error":{"message":"permission denied"},"item":"/x"}'
    )
    assert error == parser.ItemError("permission denied", "/x", "")
    assert parser.parse_event('{"message_type":"exit_error","code":12,"message":"bad"}') == (
        parser.ExitError(12, "bad")
    )
    assert parser.parse_event("plain text") == parser.TextLine("plain text")
    assert parser.parse_event("  ") is None


def test_parse_snapshots_sorted_newest_first():
    snapshots = parser.parse_snapshots(SNAPSHOTS)
    assert [s.short_id for s in snapshots] == ["c2", "b1737d52"]
    older = snapshots[1]
    assert older.job_id == "j1"
    assert older.user_tags == ["laptop"]
    assert older.time.microsecond == 217316


def test_parse_ls_skips_snapshot_and_parent():
    lines = [
        '{"message_type":"snapshot","struct_type":"snapshot","id":"x"}',
        '{"name":"src","type":"dir","path":"/src","struct_type":"node"}',
        '{"name":"b.txt","type":"file","path":"/src/b.txt","size":3,"struct_type":"node"}',
        (
            '{"name":"a","type":"dir","path":"/src/a","struct_type":"node",'
            '"mtime":"2026-12-09T10:18:12+01:00"}'
        ),
    ]
    output = "\n".join(lines)
    nodes = parser.parse_ls(output, "/src/")
    assert [(n.name, n.is_dir) for n in nodes] == [("a", True), ("b.txt", False)]


def test_parse_forget():
    output = (
        '[{"keep":[{"time":"2026-12-09T10:00:00Z","id":"k","paths":[]}],'
        '"remove":[{"time":"2026-12-08T10:00:00Z","id":"r","paths":[]}],'
        '"reasons":[{"snapshot":{"id":"k"},"matches":["last snapshot"]}]}]'
    )
    group = parser.parse_forget(output)[0]
    assert [s.id for s in group.keep] == ["k"]
    assert [s.id for s in group.remove] == ["r"]
    assert group.reasons == {"k": ["last snapshot"]}


def test_parse_dry_run_lines():
    verbose = parser.parse_event(
        '{"message_type":"verbose_status","action":"modified","item":"/a.txt",'
        '"data_size":11,"data_size_in_repo":93}'
    )
    assert verbose == parser.Verbose("modified", "/a.txt", 11, 93)
    assert parser.parse_event('{"message_type":"excluded_item","item":"/x.tmp"}') == (
        parser.Excluded("/x.tmp")
    )
