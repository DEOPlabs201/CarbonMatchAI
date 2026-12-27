"""Evidence bundle assembly and full IFC import orchestrator (Section 6.6-6.8)."""

from __future__ import annotations

from pathlib import Path
from typing import Literal

from pydantic import BaseModel

from .intake import IntakeResult, validate_ifc_file
from .materials import resolve_materials
from .parse import CANONICAL_CLASS_NAMES, ParsedModel, StepEntity
from .quantities import Quantity, extract_quantities


class EvidenceBundle(BaseModel):
    ifc_class: str
    predefined_type: str | None = None
    name: str | None = None
    object_type: str | None = None
    tag: str | None = None
    type_name: str | None = None
    classification_refs: list[str] = []
    property_hints: dict[str, str] = {}
    dimensions_summary: str | None = None
    container: str | None = None

    def stable_part(self) -> tuple:
        return (
            self.ifc_class,
            self.predefined_type,
            self.name,
            self.object_type,
            self.tag,
            self.type_name,
            tuple(self.classification_refs),
            self.container,
        )


class ElementRecord(BaseModel):
    model_hash: str
    global_id: str
    ifc_class: str
    predefined_type: str | None
    portion_index: int
    declared_material: str | None
    material_basis: Literal[
        "single", "layer_set", "profile_set", "constituent_set", "list", "none"
    ]
    quantities: dict[str, Quantity]
    evidence: EvidenceBundle
    container: str | None
    warnings: list[str] = []
    always_flag: bool = False


class ImportReport(BaseModel):
    intake: dict
    total_elements: int
    total_portions: int
    excluded_counts: dict[str, int]
    failure_modes: dict[str, int]
    records: list[ElementRecord]


def _find_spatial_container(model: ParsedModel, element: StepEntity) -> str | None:
    eid_ref = f"#{element.eid}"
    for rel in model.by_type("IfcRelContainedInSpatialStructure"):
        related = rel.args[4] if len(rel.args) > 4 and isinstance(rel.args[4], list) else []
        if eid_ref in related:
            container = model.get(rel.args[5] if len(rel.args) > 5 else None)
            if container and len(container.args) > 2:
                return str(container.args[2])
    return None


_HINT_KEYWORDS = (
    "fire",
    "acoustic",
    "thermal",
    "transmittance",
    "reference",
    "loadbearing",
    "isexternal",
)

# Broad SI magnitude bounds (min, max) to flag unit inconsistencies (Section 6.8, Table 23).
_MAGNITUDE_BOUNDS: dict[str, tuple[float, float]] = {
    "volume": (1e-4, 1e4),
    "area": (1e-3, 1e5),
    "length": (1e-2, 1e3),
}


def _extract_classification_refs(ifc_element: object | None) -> list[str]:
    if ifc_element is None:
        return []
    refs: list[str] = []
    try:
        for rel in getattr(ifc_element, "HasAssociations", ()) or ():
            if rel.is_a("IfcRelAssociatesClassification"):
                relating = getattr(rel, "RelatingClassification", None)
                if relating is None:
                    continue
                ident = getattr(relating, "Identification", None) or getattr(
                    relating, "ItemReference", None
                )
                name = getattr(relating, "Name", None)
                label = " ".join(str(x) for x in (ident, name) if x).strip()
                if label:
                    refs.append(label)
    except Exception:
        pass
    return refs


def _extract_property_hints(ifc_element: object | None) -> dict[str, str]:
    if ifc_element is None:
        return {}
    hints: dict[str, str] = {}
    try:
        import ifcopenshell.util.element as ue

        try:
            psets = ue.get_psets(ifc_element, psets_only=True, should_inherit=True)
        except TypeError:
            all_psets = ue.get_psets(ifc_element)
            psets = {
                k: v for k, v in all_psets.items() if "Quantit" not in k and not k.startswith("Qto_")
            }
        for pname, props in psets.items():
            if not isinstance(props, dict):
                continue
            for key, val in props.items():
                if key == "id" or val is None or val == "":
                    continue
                if any(tok in str(key).lower() for tok in _HINT_KEYWORDS):
                    hints[f"{pname}.{key}"] = str(val)
    except Exception:
        pass
    return hints


def _check_unit_magnitudes(quantities: dict[str, Quantity]) -> list[str]:
    warnings: list[str] = []
    for kind, q in quantities.items():
        bounds = _MAGNITUDE_BOUNDS.get(kind)
        if bounds is None:
            continue
        low, high = bounds
        if q.value < low or q.value > high:
            warnings.append(
                f"Unit magnitude check warning: {kind}={q.value:.4g} {q.unit} "
                f"outside expected range [{low:g}, {high:g}] {q.unit}"
            )
    return warnings


def _build_evidence(
    model: ParsedModel,
    element: StepEntity,
    quantities: dict[str, Quantity],
    container: str | None,
    ifc_element: object | None = None,
) -> EvidenceBundle:
    ifc_class = CANONICAL_CLASS_NAMES.get(element.ifc_type, element.ifc_type)
    name = str(element.args[2]) if len(element.args) > 2 and element.args[2] else None
    object_type = str(element.args[4]) if len(element.args) > 4 and element.args[4] else None
    predefined = str(element.args[-1]) if element.args and isinstance(element.args[-1], str) else None
    tag: str | None = None
    type_name: str | None = None
    classification_refs: list[str] = []
    property_hints: dict[str, str] = {}

    if ifc_element is not None:
        try:
            import ifcopenshell.util.element as ue

            if getattr(ifc_element, "Tag", None):
                tag = str(ifc_element.Tag)
            ifc_predefined = ue.get_predefined_type(ifc_element)
            if ifc_predefined:
                predefined = str(ifc_predefined)
            el_type = ue.get_type(ifc_element)
            if el_type is not None:
                type_name = getattr(el_type, "Name", None) or el_type.is_a()
        except Exception:
            pass
        classification_refs = _extract_classification_refs(ifc_element)
        property_hints = _extract_property_hints(ifc_element)

    dims = ", ".join(f"{k}={v.value:.3g} {v.unit}" for k, v in quantities.items())
    return EvidenceBundle(
        ifc_class=ifc_class,
        predefined_type=predefined,
        name=name,
        object_type=object_type,
        tag=tag,
        type_name=type_name,
        classification_refs=classification_refs,
        property_hints=property_hints,
        dimensions_summary=dims or None,
        container=container,
    )


def import_ifc(path: Path) -> ImportReport:
    """Validate, parse, quantify, resolve materials, and emit ElementRecords."""
    intake: IntakeResult = validate_ifc_file(path)
    if not intake.accepted:
        raise ValueError(intake.rejection_reason or "IFC validation failed")

    model = ParsedModel(path)
    ifc_model = None
    ifc_elements_by_guid: dict[str, object] = {}
    try:
        import ifcopenshell

        ifc_model = ifcopenshell.open(str(path))
        for ifc_el in ifc_model.by_type("IfcProduct"):
            guid = getattr(ifc_el, "GlobalId", None)
            if guid:
                ifc_elements_by_guid[str(guid)] = ifc_el
    except Exception:
        ifc_model = None

    elements = model.get_in_scope_elements()
    excluded = model.get_excluded_counts()

    records: list[ElementRecord] = []
    failure_modes: dict[str, int] = {
        "missing_material": 0,
        "generic_material": 0,
        "no_quantities": 0,
        "proxy_element": 0,
        "layer_zero_thickness": 0,
        "duplicate_elements": 0,
        "unit_magnitude_mismatch": 0,
        "missing_spatial_structure": 0,
    }
    seen_element_signatures: dict[tuple, str] = {}

    for el in elements:
        global_id = str(el.args[0]) if el.args else f"EID-{el.eid}"
        ifc_class = CANONICAL_CLASS_NAMES.get(el.ifc_type, el.ifc_type)
        ifc_el = ifc_elements_by_guid.get(global_id)
        container = _find_spatial_container(model, el)
        if container is None and ifc_el is not None:
            try:
                import ifcopenshell.util.element as ue

                spatial = ue.get_container(ifc_el)
                if spatial is not None:
                    container = getattr(spatial, "Name", None) or spatial.is_a()
            except Exception:
                pass
        quantities = extract_quantities(
            model,
            el,
            ifc_model=ifc_model,
            ifc_element=ifc_el,
            model_hash=intake.model_hash,
        )
        evidence = _build_evidence(model, el, quantities, container, ifc_element=ifc_el)
        portions = resolve_materials(model, el, quantities)

        is_proxy = el.ifc_type == "IFCBUILDINGELEMENTPROXY"
        if is_proxy:
            failure_modes["proxy_element"] += 1
        if not quantities:
            failure_modes["no_quantities"] += 1
        if container is None:
            failure_modes["missing_spatial_structure"] += 1

        unit_warnings = _check_unit_magnitudes(quantities)
        if unit_warnings:
            failure_modes["unit_magnitude_mismatch"] += 1

        duplicate_warning: str | None = None
        if quantities and ifc_el is not None:
            placement_sig = str(getattr(ifc_el, "ObjectPlacement", "") or "")
            qty_sig = tuple(sorted((k, round(v.value, 4), v.unit) for k, v in quantities.items()))
            dup_key = (ifc_class, placement_sig, qty_sig)
            if dup_key in seen_element_signatures:
                failure_modes["duplicate_elements"] += 1
                duplicate_warning = (
                    f"Possible duplicate of {seen_element_signatures[dup_key]} "
                    "(identical class, placement, and quantities); reported, not removed"
                )
            else:
                seen_element_signatures[dup_key] = global_id

        for p in portions:
            if p.declared_material is None:
                if any("Generic" in w for w in p.warnings):
                    failure_modes["generic_material"] += 1
                else:
                    failure_modes["missing_material"] += 1
            if any("zero or missing thicknesses" in w for w in p.warnings):
                failure_modes["layer_zero_thickness"] += 1

            warns = list(intake.warnings) + list(p.warnings) + unit_warnings
            if container is None:
                warns.append("Missing spatial container; storey breakdown omitted for this element")
            if duplicate_warning:
                warns.append(duplicate_warning)
            if is_proxy:
                warns.append("IfcBuildingElementProxy: always flagged for technical review (Section 6.3)")

            records.append(
                ElementRecord(
                    model_hash=intake.model_hash,
                    global_id=global_id,
                    ifc_class=ifc_class,
                    predefined_type=evidence.predefined_type,
                    portion_index=p.portion_index,
                    declared_material=p.declared_material,
                    material_basis=p.material_basis,
                    quantities=p.quantities,
                    evidence=evidence,
                    container=container,
                    warnings=warns,
                    always_flag=is_proxy,
                )
            )

    return ImportReport(
        intake={
            "file_name": intake.file_name,
            "file_size_bytes": intake.file_size_bytes,
            "model_hash": intake.model_hash,
            "schema": intake.schema,
            "warnings": intake.warnings,
            "steps": [s.__dict__ for s in intake.steps],
        },
        total_elements=len(elements),
        total_portions=len(records),
        excluded_counts=excluded,
        failure_modes=failure_modes,
        records=records,
    )
