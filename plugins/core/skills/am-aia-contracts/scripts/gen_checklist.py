"""Make an AIA contract checklist as markdown.

Input is one JSON object. Give it as a file path, or pipe it on stdin.
Output is markdown on stdout, or in a file with --out.

This script holds selection logic only. It does not copy AIA contract
text, and it does not write contract language.

Example input:
    {"scenario": "which-form", "delivery": "design-bid-build",
     "pricing": "stipulated-sum", "scale": "standard",
     "building_type": "commercial", "role": "architect"}

Scenarios: which-form, pre-sign-review, construction-admin.
"""

import argparse
import json
import sys
from pathlib import Path

DATA_PATH = Path(__file__).parents[1] / "data" / "contracts.json"

ENUMS = {
    "scenario": ["which-form", "pre-sign-review", "construction-admin"],
    "delivery": ["design-bid-build", "cm-adviser", "cm-constructor",
                 "design-build"],
    "pricing": ["stipulated-sum", "cost-plus-gmp", "cost-plus-no-gmp",
                "undecided"],
    "scale": ["small", "limited-scope", "standard", "complex"],
    "building_type": ["residential", "commercial", "mixed-use",
                      "institutional"],
    "role": ["architect", "owner", "contractor"],
    "scope": ["full", "specialist"],
    "bim": ["none", "project-wide-enumerated",
            "project-wide-not-enumerated", "design-team",
            "construction-team"],
    "sustainable": ["yes", "no"],
}
DEFAULTS = {
    "scenario": "which-form",
    "delivery": "design-bid-build",
    "pricing": "undecided",
    "scale": "standard",
    "building_type": "commercial",
    "role": "architect",
    "scope": "full",
    "bim": "none",
    "sustainable": "no",
}


def load_data():
    with open(DATA_PATH, encoding="utf-8") as handle:
        return json.load(handle)


def validate(params):
    """Return a clean params dict, or raise ValueError with legal values."""
    if not isinstance(params, dict):
        raise ValueError("input must be one JSON object")
    unknown = sorted(set(params) - set(ENUMS))
    if unknown:
        raise ValueError(
            "unknown field(s): %s. Legal fields: %s"
            % (", ".join(unknown), ", ".join(sorted(ENUMS))))
    clean = dict(DEFAULTS)
    for field, value in params.items():
        if value not in ENUMS[field]:
            raise ValueError(
                "%s must be one of: %s (got %r)"
                % (field, ", ".join(ENUMS[field]), value))
        clean[field] = value
    return clean


def recommend(params):
    """Return (form ids, reasons, warnings) for the project parameters."""
    delivery = params["delivery"]
    pricing = params["pricing"]
    scale = params["scale"]
    forms, reasons, warnings = [], [], []

    if params["scope"] == "specialist" and delivery != "design-build":
        forms.append("B102")
        reasons.append(
            "Scope is specialist, with no full basic services. B102 gives "
            "terms with no predefined scope. Add a scope document that "
            "lists each service.")
        warnings.append(
            "B102 has no scope in the form. If the scope document is "
            "thin, no text says what you must do.")

    if delivery == "design-bid-build":
        if scale == "small":
            forms += ["B105", "A105"]
            reasons.append(
                "Small project. The short forms B105 and A105 fit a small "
                "house or a small commercial project. The price is a "
                "stipulated sum.")
            if pricing in ("cost-plus-gmp", "cost-plus-no-gmp"):
                warnings.append(
                    "You picked cost-plus pricing, but A105 is a "
                    "stipulated sum form. Move up to A104, or change the "
                    "pricing.")
        elif scale == "limited-scope":
            forms += ["B104", "A104"]
            reasons.append(
                "Limited scope. The abbreviated forms B104 and A104 work "
                "as a pair. A104 has short general conditions in the "
                "form, so it does not need A201.")
            warnings.append(
                "If you add C401 or A401 to an abbreviated pair, check "
                "the fit with a lawyer and an insurance broker. Short "
                "forms and full forms do not always align.")
        else:
            forms.append("B103" if scale == "complex" else "B101")
            if scale == "complex":
                reasons.append(
                    "Complex project. B103 fits a large project where "
                    "the owner hires cost and schedule help, or where "
                    "work is fast-track or phased.")
                warnings.append(
                    "B103 assumes the owner hires cost and schedule "
                    "help. If no one holds those roles, the duties fall "
                    "into a gap.")
            else:
                reasons.append(
                    "Standard design-bid-build project. B101 is the "
                    "flagship owner-architect form. It works with A201.")
            by_pricing = {"stipulated-sum": "A101",
                          "cost-plus-gmp": "A102",
                          "cost-plus-no-gmp": "A103"}
            if pricing in by_pricing:
                forms.append(by_pricing[pricing])
                reasons.append(
                    "Pricing is %s, so the owner-contractor form is %s."
                    % (pricing, by_pricing[pricing]))
            else:
                forms += ["A101", "A102", "A103"]
                warnings.append(
                    "Pricing is undecided. Pick one owner-contractor "
                    "form: A101 for a stipulated sum, A102 for cost "
                    "plus a fee with a GMP, or A103 for cost plus a "
                    "fee with no GMP. Do not sign with all three.")
            forms.append("A201")
            reasons.append(
                "A201 holds the general conditions. The "
                "owner-contractor form refers to it. The architect "
                "does not sign A201.")
        forms.append("C401")
        reasons.append(
            "Use C401 when the architect hires consultants, so "
            "consultant duties align with architect duties.")
        if scale in ("standard", "complex"):
            forms.append("A401")
            reasons.append("Use A401 for contractor and subcontractor "
                           "agreements in this family.")

    elif delivery == "cm-adviser":
        forms += ["C132", "B132", "A132", "A232", "C401"]
        reasons.append(
            "The construction manager is an adviser only. The owner "
            "signs C132 with the CM, B132 with the architect, and "
            "A132 with the contractor. A232 holds the general "
            "conditions for this family.")
        reasons.append(
            "The CM does not do the construction. Construction risk "
            "stays with the contractor.")
        warnings.append(
            "Do not use A201 here. This family uses A232. A mix breaks "
            "cross-references.")

    elif delivery == "cm-constructor":
        forms.append("B133")
        if pricing == "cost-plus-no-gmp":
            forms.append("A134")
            reasons.append(
                "CM as constructor with no GMP. A134 is cost plus a "
                "fee with no cap. The owner carries cost overruns.")
        else:
            forms.append("A133")
            reasons.append(
                "CM as constructor with a GMP. A133 is cost plus a "
                "fee with a cap. Define GMP assumptions, allowances, "
                "and how savings split.")
            if pricing != "cost-plus-gmp":
                warnings.append(
                    "Pricing is %s. This family is built for cost plus "
                    "a fee. Confirm the pricing before you pick A133 "
                    "or A134." % pricing)
        forms += ["A201", "C401", "A401"]
        reasons.append(
            "B133 is the owner-architect form for this family. A201 "
            "holds the general conditions.")

    elif delivery == "design-build":
        forms += ["A141", "B141", "C141", "C441"]
        reasons.append(
            "Design-build. One design-builder does design and "
            "construction. The owner signs A141 with the "
            "design-builder.")
        reasons.append(
            "The architect works for the design-builder under B141, "
            "not for the owner. C141 is for an owner consultant. "
            "C441 is for an architect consultant.")
        warnings.append(
            "Check the current AIA list to confirm the edition and "
            "form numbers for the design-build family. Sources "
            "disagree, so this checklist does not fix a year.")
        warnings.append(
            "Do not use B101 or A201 here. They belong to the "
            "conventional family, where the architect works for the "
            "owner.")

    if (params["building_type"] == "residential"
            and scale in ("standard", "complex")):
        warnings.append(
            "Residential does not mean small. A large or complex "
            "house, a multi-unit project, or a mixed-use project "
            "needs the standard or complex forms, not the short "
            "forms.")
    if pricing == "stipulated-sum" and delivery == "design-bid-build":
        reasons.append(
            "A stipulated sum needs drawings that are complete "
            "enough to price. Cost risk in the scope sits mainly "
            "with the contractor.")
    if pricing == "cost-plus-no-gmp":
        warnings.append(
            "Cost plus a fee with no GMP puts overrun risk mainly "
            "on the owner. The owner needs a clear cost definition "
            "and audit rights.")
    bim = params["bim"]
    if bim == "project-wide-enumerated":
        if delivery == "design-build":
            forms.append("E242")
            warnings.append(
                "You asked for enumerated model versions, but E242, "
                "the design-build BIM exhibit, enumerates no model "
                "versions. Confirm the reliance you need with a "
                "lawyer before you sign.")
        else:
            forms.append("E201")
            reasons.append(
                "Models are shared with project participants and "
                "listed model versions are contract documents, so "
                "the BIM exhibit is E201.")
            warnings.append(
                "E201 gives the widest model reliance. Name each "
                "enumerated version and keep version control tight.")
    elif bim == "project-wide-not-enumerated":
        if delivery == "design-build":
            forms.append("E242")
            reasons.append(
                "Design-build project with models shared among "
                "participants and no enumerated model versions, so "
                "the BIM exhibit is E242.")
        else:
            forms.append("E202")
            reasons.append(
                "Models are shared with project participants for "
                "coordination, and model versions are not contract "
                "documents, so the BIM exhibit is E202.")
    elif bim == "design-team":
        forms.append("E401")
        reasons.append(
            "Models are shared solely within the design team, so "
            "the BIM exhibit is E401. Attach it to the B form and "
            "to C401 consultant agreements.")
    elif bim == "construction-team":
        forms.append("E402")
        reasons.append(
            "Models are shared solely within the construction "
            "team, so the BIM exhibit is E402. Attach it on the "
            "construction side, such as with A401.")
    if params["sustainable"] == "yes":
        by_delivery = {"cm-adviser": "E235",
                       "cm-constructor": "E234"}
        exhibit = by_delivery.get(delivery, "E204")
        forms.append(exhibit)
        reasons.append(
            "The project has a sustainable objective, so attach "
            "%s, the sustainable projects exhibit for this "
            "delivery method. D503 is a guide for sustainable "
            "projects. It is not an agreement." % exhibit)
        warnings.append(
            "State the sustainable objective as a goal with named "
            "duties. A guaranteed certification level or energy "
            "result is a red flag. See RF22.")
        if delivery == "design-build":
            warnings.append(
                "E204 is built for the conventional family. Check "
                "the current AIA list for the sustainable exhibit "
                "that fits a design-build project.")
    forms.append("A305")
    reasons.append(
        "Use A305 in procurement to check contractor qualifications. "
        "It is not a construction contract.")
    # Keep order, drop duplicates (B102 specialist case can repeat).
    seen, unique = set(), []
    for form_id in forms:
        if form_id not in seen:
            seen.add(form_id)
            unique.append(form_id)
    return unique, reasons, warnings


def form_line(form):
    edition = form["edition"]
    if edition == "verify-current":
        edition_text = "edition: check the current AIA list"
    else:
        edition_text = "edition year in the source check: %s" % edition
    return "- [ ] **%s** (%s). %s Signs: %s" % (
        form["id"], edition_text, form["purpose"], form["signatories"])


def build_checklist(params, data):
    params = validate(params)
    by_id = {form["id"]: form for form in data["forms"]}
    form_ids, reasons, warnings = recommend(params)
    lines = []
    lines.append("# AIA contract checklist")
    lines.append("")
    lines.append("> **Not legal advice.** %s" % data["disclaimer"])
    lines.append(">")
    lines.append("> %s" % data["copyright"])
    lines.append(">")
    lines.append("> %s" % data["edition_note"])
    lines.append("")
    lines.append("Scenario: `%s`. Delivery: `%s`. Pricing: `%s`. "
                 "Scale: `%s`. Building type: `%s`. Role: `%s`."
                 % (params["scenario"], params["delivery"],
                    params["pricing"], params["scale"],
                    params["building_type"], params["role"]))
    lines.append("")

    lines.append("## Recommended forms")
    lines.append("")
    for form_id in form_ids:
        lines.append(form_line(by_id[form_id]))
    lines.append("")
    lines.append("Why this set:")
    lines.append("")
    for reason in reasons:
        lines.append("- %s" % reason)
    if warnings:
        lines.append("")
        lines.append("Do not mix, and other warnings:")
        lines.append("")
        for warning in warnings:
            lines.append("- %s" % warning)
    lines.append("")
    lines.append("Decision checks:")
    lines.append("")
    for check in (
            "Delivery method is set, and you know who the architect "
            "client is: owner or design-builder.",
            "Pricing method is set. Drawings are complete enough for "
            "a stipulated sum, or GMP assumptions and allowances are "
            "written.",
            "Scale fits the forms. Short forms on a complex project "
            "give too little text. Full forms on a small house cost "
            "too much to negotiate and manage.",
            "All forms come from one family, and edition years work "
            "together.",
            "Lender, owner legal team, and insurance do not require "
            "other forms or added text.",
            "Each exhibit fits the delivery method and the sharing "
            "scope, and the base agreement names each exhibit."):
        lines.append("- [ ] %s" % check)
    lines.append("")

    lines.append("## Red flags to check before you sign")
    lines.append("")
    lines.append("Check the type of term and its direction. Do not "
                 "copy contract text into notes. If a check fails, "
                 "stop. Send the text to a lawyer and an insurance "
                 "broker.")
    lines.append("")
    group = None
    for flag in data["red_flags"]:
        if flag["group"] != group:
            group = flag["group"]
            lines.append("### %s" % group)
            lines.append("")
        lines.append("- [ ] **%s %s.** %s"
                     % (flag["id"], flag["title"], flag["check"]))
    lines.append("")

    lines.append("## Construction administration duties and G forms")
    lines.append("")
    lines.append("The architect explains the documents, judges if "
                 "work accords with them, and certifies payment. The "
                 "contractor controls means, methods, sequence, and "
                 "site safety. Observation is not inspection and not "
                 "supervision.")
    lines.append("")
    for task in data["ca_tasks"]:
        forms_text = ", ".join(task["forms"]) if task["forms"] \
            else "no core G form"
        lines.append("- [ ] **%s.** %s Forms: %s. %s"
                     % (task["duty"], task["architect_does"],
                        forms_text, task["issued_by"]))
    lines.append("")
    lines.append("Price or time changes go in writing only: G709 to "
                 "ask for a price, G701 for an agreed change, G714 "
                 "to direct work before price is agreed, and G710 "
                 "for a minor change with no price or time change.")
    lines.append("")
    lines.append("## Sources")
    lines.append("")
    lines.append("Checked %s. Check the current AIA list again "
                 "before you use a form." % data["sources_checked"])
    lines.append("")
    for source in data["sources"]:
        lines.append("- %s: %s" % (source["title"], source["url"]))
    lines.append("")
    lines.append("End note: this checklist is not legal advice. Ask "
                 "a lawyer and an insurance broker to review the "
                 "actual text before you sign.")
    lines.append("")
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Make an AIA contract checklist as markdown.")
    parser.add_argument("input", nargs="?", default="-",
                        help="JSON input file, or - for stdin")
    parser.add_argument("--out", help="write markdown to this file")
    args = parser.parse_args(argv)
    try:
        if args.input == "-":
            raw = sys.stdin.read()
        else:
            with open(args.input, encoding="utf-8") as handle:
                raw = handle.read()
        params = json.loads(raw) if raw.strip() else {}
        text = build_checklist(params, load_data())
    except (OSError, ValueError) as error:
        print("error: %s" % error, file=sys.stderr)
        return 2
    if args.out:
        with open(args.out, "w", encoding="utf-8") as handle:
            handle.write(text)
    else:
        sys.stdout.write(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
