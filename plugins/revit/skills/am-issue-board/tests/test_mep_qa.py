import json
import os
import sys
import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "scripts"))

from mep_qa import (
    check_mep_system,
    check_open_connectors,
    check_sizing_and_flow,
    check_clearance_zones,
    run_mep_audit,
)


@pytest.fixture
def clean_mep_elements():
    return [
        {
            "id": 101,
            "category": "Ducts",
            "level": "Level 1",
            "location": {"x": 10.0, "y": 20.0, "z": 12.0},
            "parameters": {
                "System Type": "Supply Air",
                "System Name": "SA-01",
                "Width": 24.0,
                "Height": 12.0,
                "Flow": "1200 CFM",
            },
            "connectors": [
                {"isConnected": True, "domain": "Hvac", "origin": {"x": 10.0, "y": 20.0, "z": 12.0}},
                {"isConnected": True, "domain": "Hvac", "origin": {"x": 30.0, "y": 20.0, "z": 12.0}},
            ],
        },
        {
            "id": 102,
            "category": "Pipes",
            "level": "Level 1",
            "parameters": {
                "System Type": "Domestic Cold Water",
                "System Name": "CW-Main",
                "Size": '2 1/2"',
            },
            "connectors": [
                {"isConnected": True, "domain": "Piping"},
                {"isConnected": True, "domain": "Piping"},
            ],
        },
        {
            "id": 103,
            "category": "Mechanical Equipment",
            "name": "Air Handling Unit AHU-1",
            "level": "Roof",
            "parameters": {
                "System Type": "Supply Air",
                "System Name": "SA-01",
                "Clearance Zone": "36-inch front access",
            },
            "connectors": [],
        },
    ]


@pytest.fixture
def seeded_error_mep_elements():
    return [
        # Missing system type & missing dimensions
        {
            "id": 201,
            "category": "Ducts",
            "level": "Level 2",
            "parameters": {
                "System Type": "Undefined",
                "System Name": "",
            },
            "connectors": [],
        },
        # Open connector on duct fitting
        {
            "id": 202,
            "category": "Duct Fittings",
            "level": "Level 2",
            "parameters": {
                "System Type": "Supply Air",
                "System Name": "SA-02",
            },
            "connectors": [
                {"isConnected": True, "domain": "Hvac"},
                {"isConnected": False, "domain": "Hvac", "origin": {"x": 5.0, "y": 10.0, "z": 14.0}},
            ],
        },
        # Non-standard system prefix & zero flow
        {
            "id": 203,
            "category": "Ducts",
            "level": "Level 2",
            "parameters": {
                "System Type": "Supply Air",
                "System Name": "CustomDuctRun-99",
                "Width": 12.0,
                "Height": 8.0,
                "Flow": "0 CFM",
            },
            "connectors": [],
        },
        # Mechanical equipment with no clearance zone
        {
            "id": 204,
            "category": "Mechanical Equipment",
            "name": "Chiller CH-1",
            "level": "Basement",
            "parameters": {
                "System Type": "Chilled Water",
                "System Name": "CHW-01",
            },
            "connectors": [],
        },
    ]


def test_clean_model_has_zero_findings(clean_mep_elements):
    result = run_mep_audit(clean_mep_elements)
    assert result["total_elements_audited"] == 3
    assert result["total_findings"] == 0
    assert result["summary"]["errors"] == 0
    assert result["summary"]["warnings"] == 0


def test_seeded_errors_reported_accurately(seeded_error_mep_elements):
    result = run_mep_audit(seeded_error_mep_elements)
    assert result["total_elements_audited"] == 4
    assert result["total_findings"] > 0

    rule_ids = [f["ruleId"] for f in result["findings"]]
    # Should report SYS, CON, FLOW, and CLR rules
    assert "MEP-SYS-01" in rule_ids
    assert "MEP-CON-01" in rule_ids
    assert "MEP-FLOW-01" in rule_ids
    assert "MEP-CLR-01" in rule_ids

    # Unconnected connector error
    con_findings = [f for f in result["findings"] if f["ruleId"] == "MEP-CON-01"]
    assert len(con_findings) == 1
    assert con_findings[0]["elementId"] == 202
    assert con_findings[0]["severity"] == "error"

    # Missing clearance zone warning
    clr_findings = [f for f in result["findings"] if f["ruleId"] == "MEP-CLR-01"]
    assert len(clr_findings) == 1
    assert clr_findings[0]["elementId"] == 204


def test_cli_execution_with_output_file(tmp_path, seeded_error_mep_elements):
    in_file = tmp_path / "mep_in.json"
    out_file = tmp_path / "mep_out.json"

    with open(in_file, "w") as f:
        json.dump(seeded_error_mep_elements, f)

    script = os.path.join(HERE, "..", "scripts", "mep_qa.py")
    ret = os.system(f'python "{script}" "{in_file}" --output "{out_file}"')
    # Script exits with 1 when errors exist, but writes output file
    assert os.path.exists(out_file)

    with open(out_file, "r") as f:
        saved_data = json.load(f)
    assert saved_data["total_findings"] > 0
    assert "findings" in saved_data


@pytest.mark.parametrize("flow", [None, "", "unavailable", "NaN CFM", float("inf"), True])
def test_active_duct_reports_missing_or_unreadable_flow(clean_mep_elements, flow):
    duct = clean_mep_elements[0]
    duct["parameters"]["Flow"] = flow
    findings = run_mep_audit([duct])["findings"]
    assert [(finding["ruleId"], finding["severity"], finding["elementId"]) for finding in findings] == [
        ("MEP-FLOW-01", "warning", 101)
    ]
    assert "no readable calculated flow" in findings[0]["message"]


@pytest.mark.parametrize("flow", ["125 l/s", "1.4 m³/s", "40 Cfm", 0.5])
def test_positive_flow_is_clean(clean_mep_elements, flow):
    duct = clean_mep_elements[0]
    duct["parameters"]["Flow"] = flow
    assert run_mep_audit([duct])["findings"] == []


@pytest.mark.parametrize("flow", ["0 L/s", "-2 m³/h"])
def test_nonpositive_flow_keeps_its_diagnostic(clean_mep_elements, flow):
    duct = clean_mep_elements[0]
    duct["parameters"]["Flow"] = flow
    findings = run_mep_audit([duct])["findings"]
    assert [(finding["ruleId"], finding["elementId"]) for finding in findings] == [("MEP-FLOW-01", 101)]
    assert "zero or negative calculated flow" in findings[0]["message"]


@pytest.mark.parametrize("connectors", [None, [], {}, [{"domain": "Hvac"}], [{"isConnected": 0}],
                                        [{"isConnected": "false"}], [None]])
def test_missing_connector_evidence_is_not_a_verified_connection(clean_mep_elements, connectors):
    duct = clean_mep_elements[0]
    duct["connectors"] = connectors
    findings = run_mep_audit([duct])["findings"]
    assert [(row["ruleId"], row["severity"], row["elementId"]) for row in findings] == [
        ("MEP-CON-02", "warning", 101),
    ]


def test_partial_connector_evidence_preserves_verified_open_end(clean_mep_elements):
    duct = clean_mep_elements[0]
    duct["connectors"] = [{"isConnected": False, "origin": {"x": 1, "y": 2, "z": 3}}, {}]
    findings = run_mep_audit([duct])["findings"]
    assert [(row["ruleId"], row["severity"], row["elementId"]) for row in findings] == [
        ("MEP-CON-01", "error", 101),
        ("MEP-CON-02", "warning", 101),
    ]
    assert findings[0]["location"] == {"x": 1, "y": 2, "z": 3}


@pytest.mark.parametrize(("category", "parameters"), [
    ("Ducts", {"Diameter": "200 mm"}),
    ("Flex Ducts", {"Width": "12 in", "Height": "6 in"}),
    ("Pipes", {"Size": '2 1/2"'}),
    ("Flex Pipes", {"Size": "DN 25"}),
    ("Conduits", {"Diameter": "3/4″"}),
    ("Cable Trays", {"Width": "0.3 m", "Height": "50 mm"}),
])
def test_recognized_sizes_do_not_create_findings(category, parameters):
    assert check_sizing_and_flow({"id": 101, "category": category, "parameters": parameters}) == []


@pytest.mark.parametrize(("category", "parameters"), [
    ("Ducts", {"Width": "0 mm", "Height": "100 mm", "Diameter": True}),
    ("Pipes", {"Size": '2 1/0"', "Diameter": -5}),
    ("Conduits", {"Diameter": "unavailable", "Size": "DN 0"}),
    ("Cable Trays", {"Width": 10, "Height": float("inf")}),
])
def test_invalid_sizes_cannot_pass(category, parameters):
    findings = check_sizing_and_flow({"id": 101, "category": category, "parameters": parameters})
    assert [(item["ruleId"], item["severity"], item["elementId"]) for item in findings] == [
        ("MEP-FLOW-01", "error", 101),
    ]


def test_cli_refuses_empty_and_ambiguous_inventories(tmp_path):
    import subprocess

    source = tmp_path / "extract.json"
    output = tmp_path / "findings.json"
    script = os.path.join(HERE, "..", "scripts", "mep_qa.py")
    command = [sys.executable, script, str(source), "--output", str(output)]
    first = {"id": 1, "category": "Ducts", "parameters": {}}
    for raw in ({}, [], {"elements": []}, [None], [dict(first, parameters=[])],
                [first, dict(first, id="1")], [dict(first, id=True)]):
        source.write_text(json.dumps(raw))
        result = subprocess.run(command, capture_output=True, text=True)
        assert result.returncode == 2 and result.stdout == ""
        assert "could not read the input" in result.stderr
        assert not output.exists()

    source.write_text(json.dumps({"elements": [first]}))
    result = subprocess.run(command, capture_output=True, text=True)
    assert result.returncode == 1
    assert json.loads(output.read_text())["total_elements_audited"] == 1


def test_seeded_fixture_hits_exactly(seeded_error_mep_elements):
    findings = run_mep_audit(seeded_error_mep_elements)["findings"]
    assert [(row["id"], row["ruleId"], row["elementId"]) for row in findings] == [
        ("MEP-0001", "MEP-SYS-01", 201),
        ("MEP-0002", "MEP-CON-02", 201),
        ("MEP-0003", "MEP-FLOW-01", 201),
        ("MEP-0004", "MEP-CON-01", 202),
        ("MEP-0005", "MEP-SYS-01", 203),
        ("MEP-0006", "MEP-CON-02", 203),
        ("MEP-0007", "MEP-FLOW-01", 203),
        ("MEP-0008", "MEP-CLR-01", 204),
    ]


def _equipment(**extra):
    row = {
        "id": 301, "category": "Electrical Equipment", "name": "Panel P-1",
        "level": "Level 1",
        "parameters": {"System Type": "Power", "System Name": "FA-01"},
        "connectors": [{"isConnected": True, "domain": "Electrical"}],
        "clearance_envelope": {"min_ft": [0, 0, 0], "max_ft": [3, 3, 7]},
    }
    row.update(extra)
    return row


def test_clearance_envelope_overlap_is_exact_and_touching_is_clean():
    obstacle = {"id": 401, "category": "Walls", "min_ft": [2, 0, 0], "max_ft": [4, 3, 7]}
    findings = run_mep_audit([_equipment()], obstacles=[obstacle])["findings"]
    assert [(row["ruleId"], row["severity"], row["elementId"], row["obstacleId"]) for row in findings] == [
        ("MEP-CLR-01", "error", 301, 401),
    ]
    assert findings[0]["location"] == {"x": 2.5, "y": 1.5, "z": 3.5}
    touching = dict(obstacle, min_ft=[3, 0, 0])
    assert run_mep_audit([_equipment()], obstacles=[touching])["findings"] == []


def test_electrical_equipment_without_clearance_is_flagged():
    row = _equipment()
    del row["clearance_envelope"]
    findings = run_mep_audit([row])["findings"]
    assert [(item["ruleId"], item["elementId"]) for item in findings] == [("MEP-CLR-01", 301)]


def _run(**extra):
    row = {
        "id": 302, "category": "Pipes", "level": "Level 1",
        "parameters": {"System Type": "Domestic Cold Water", "System Name": "CW-01", "Size": "2 in"},
        "connectors": [{"isConnected": True, "domain": "Piping"}],
        "segment_ft": [[0, 1, 8], [10, 1, 8]],
    }
    row.update(extra)
    return row


def test_penetration_candidate_is_exact_and_sleeved_or_unrated_is_clean():
    host = {"id": 402, "category": "Walls", "fire_rating": "1 HR",
            "min_ft": [4, 0, 0], "max_ft": [5, 3, 10]}
    findings = run_mep_audit([_run()], hosts=[host])["findings"]
    assert [(row["ruleId"], row["severity"], row["elementId"], row["hostId"]) for row in findings] == [
        ("MEP-PEN-01", "error", 302, 402),
    ]
    assert findings[0]["location"] == {"x": 4.5, "y": 1.0, "z": 8.0}
    assert run_mep_audit([_run()], hosts=[dict(host, sleeve_run_ids=[302])])["findings"] == []
    assert run_mep_audit([_run(sleeve_host_ids=["402"])], hosts=[host])["findings"] == []
    assert run_mep_audit([_run()], hosts=[dict(host, fire_rating="")])["findings"] == []
    miss = dict(host, min_ft=[4, 2, 0], max_ft=[5, 3, 10])
    assert run_mep_audit([_run()], hosts=[miss])["findings"] == []


def test_invalid_prepared_boxes_stop_the_audit():
    from mep_qa import audit_context

    with pytest.raises(ValueError):
        audit_context({"elements": [_run()],
                       "hosts": [{"id": 402, "min_ft": [5, 0, 0], "max_ft": [4, 3, 10]}]})
    with pytest.raises(ValueError):
        run_mep_audit([_equipment(clearance_envelope={"min_ft": [0, 0], "max_ft": [1, 1, 1]})])
