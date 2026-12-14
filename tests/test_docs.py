from vehicle_handson import docs, synth


def test_doc_count_and_types():
    ds = docs.build_docs()
    assert 15 <= len(ds) <= 25
    assert {d.doc_type for d in ds} == set(docs.TYPE_LABEL)
    stems = [d.file_stem for d in ds]
    assert len(stems) == len(set(stems))


def test_trip_ids_exist_in_data():
    trips, _ = synth.generate()
    ids = {t.trip_id for t in trips}
    for d in docs.build_docs():
        for tid in d.trip_ids:
            assert tid in ids, (d.doc_no, tid)


def test_control_spec_revisions():
    revs = [(d.doc_no, d.rev) for d in docs.build_docs() if d.doc_type == "control_spec"]
    assert ("EVX-C-101", 2) in revs and ("EVX-C-101", 3) in revs


def test_render_html_has_meta_and_notice():
    d = docs.build_docs()[0]
    h = docs.render_html(d)
    assert d.doc_no in h and docs.NOTICE in h and "<table" in h


def test_fault_report_mentions_fault_trip():
    d = next(x for x in docs.build_docs() if x.doc_no == "DR-2026-034")
    assert d.trip_ids == [synth.FAULT_TRIP_ID]
    assert synth.FAULT_TRIP_ID in docs.render_html(d)
