"""Quantity extraction and SI normalisation (Section 6.4, Tables 19-20)."""

from __future__ import annotations

import hashlib
import re
from typing import Any, Literal

from pydantic import BaseModel

from .parse import ParsedModel, StepEntity


class Quantity(BaseModel):
    value: float
    unit: str  # SI explicit: m3, m2, m, kg, each
    source: Literal["base_qto", "other_qto", "geometry"]
    net_or_gross: Literal["net", "gross", "unknown"]
    set_name: str | None = None


# Table 20. Preferred quantity by element class (preferred, typical alternatives)
TABLE_20_PREFERRED_QUANTITIES: dict[str, tuple[str, ...]] = {
    "IfcWall": ("volume", "area"),
    "IfcWallStandardCase": ("volume", "area"),
    "IfcSlab": ("volume", "area"),
    "IfcColumn": ("volume", "area"),
    "IfcBeam": ("volume", "area"),
    "IfcFooting": ("volume", "area"),
    "IfcCovering": ("area",),
    "IfcPlate": ("area",),
    "IfcCurtainWall": ("area",),
    "IfcMember": ("length", "volume"),
    "IfcRailing": ("length", "volume"),
    "IfcWindow": ("count", "area", "perimeter"),
    "IfcDoor": ("count", "area", "perimeter"),
    "IfcStair": ("volume", "area"),
    "IfcRoof": ("volume", "area"),
}

UNIT_MAP: dict[str, tuple[str, str, str]] = {
    # Standard English IFC quantity names
    "NetVolume": ("volume", "m3", "net"),
    "GrossVolume": ("volume", "m3", "gross"),
    "Volume": ("volume", "m3", "unknown"),
    "NetArea": ("area", "m2", "net"),
    "GrossArea": ("area", "m2", "gross"),
    "NetSideArea": ("area", "m2", "net"),
    "GrossSideArea": ("area", "m2", "gross"),
    "NetFootprintArea": ("area", "m2", "net"),
    "GrossFootprintArea": ("area", "m2", "gross"),
    "Area": ("area", "m2", "unknown"),
    "Length": ("length", "m", "unknown"),
    "Perimeter": ("perimeter", "m", "unknown"),
    "Count": ("count", "each", "unknown"),
    "NetWeight": ("mass", "kg", "net"),
    "GrossWeight": ("mass", "kg", "gross"),
    # Localized / vendor quantity names (e.g. ArchiCAD German exports)
    "Netto-Volumen": ("volume", "m3", "net"),
    "Brutto-Volumen": ("volume", "m3", "gross"),
    "Volumen": ("volume", "m3", "unknown"),
    "Netto-Fläche": ("area", "m2", "net"),
    "Brutto-Fläche": ("area", "m2", "gross"),
    "Fläche": ("area", "m2", "unknown"),
    "Länge (A)": ("length", "m", "unknown"),
    "Länge": ("length", "m", "unknown"),
    "Umfang": ("perimeter", "m", "unknown"),
}

_STEP_HEX2_RE = re.compile(r"\\X2\\([0-9A-Fa-f]+)\\X0\\")
_GEOM_CACHE: dict[str, dict[str, Quantity]] = {}


def _decode_step_string(value: str) -> str:
    """Decode STEP \\X2\\XXXX\\X0\\ unicode escapes into plain text."""

    def _replace(match: re.Match[str]) -> str:
        hex_str = match.group(1)
        try:
            return "".join(
                chr(int(hex_str[i : i + 4], 16)) for i in range(0, len(hex_str), 4)
            )
        except ValueError:
            return match.group(0)

    return _STEP_HEX2_RE.sub(_replace, value)


def _is_base_qto_name(qto_name: str) -> bool:
    return qto_name == "BaseQuantities" or (
        qto_name.startswith("Qto_") and qto_name.endswith("BaseQuantities")
    )


def _unit_scales(ifc_model: Any | None) -> dict[str, float]:
    """Compute SI unit multipliers from IfcUnitAssignment via IfcOpenShell."""
    scales = {"m": 1.0, "m2": 1.0, "m3": 1.0, "kg": 1.0, "each": 1.0}
    if ifc_model is None:
        return scales
    try:
        import ifcopenshell.util.unit as uu

        scales["m"] = float(uu.calculate_unit_scale(ifc_model, "LENGTHUNIT") or 1.0)
        scales["m2"] = float(uu.calculate_unit_scale(ifc_model, "AREAUNIT") or 1.0)
        scales["m3"] = float(uu.calculate_unit_scale(ifc_model, "VOLUMEUNIT") or 1.0)
        scales["kg"] = float(uu.calculate_unit_scale(ifc_model, "MASSUNIT") or 1.0)
    except Exception:
        pass
    return scales


def _should_replace(existing: Quantity | None, candidate: Quantity) -> bool:
    """Apply Table 19 source preference and net-over-gross rule."""
    if existing is None:
        return True
    source_rank = {"base_qto": 3, "other_qto": 2, "geometry": 1}
    net_rank = {"net": 3, "unknown": 2, "gross": 1}
    if source_rank[candidate.source] != source_rank[existing.source]:
        return source_rank[candidate.source] > source_rank[existing.source]
    return net_rank[candidate.net_or_gross] > net_rank[existing.net_or_gross]


def _record_quantity(
    out: dict[str, Quantity],
    raw_name: str,
    val: float,
    scales: dict[str, float],
    source: Literal["base_qto", "other_qto"],
    set_name: str,
) -> None:
    decoded_name = _decode_step_string(raw_name).strip()
    mapping = UNIT_MAP.get(decoded_name) or UNIT_MAP.get(raw_name.strip())
    if mapping is None:
        return
    kind, unit, net_gross = mapping
    if val <= 0 and kind != "count":
        return
    scaled_val = float(val) * scales.get(unit, 1.0)
    candidate = Quantity(
        value=scaled_val,
        unit=unit,
        source=source,
        net_or_gross=net_gross,  # type: ignore[arg-type]
        set_name=set_name,
    )
    if _should_replace(out.get(kind), candidate):
        out[kind] = candidate


def _extract_from_ifcopenshell_qtos(
    ifc_element: Any,
    scales: dict[str, float],
) -> dict[str, Quantity]:
    """Extract quantities using ifcopenshell.util.element.get_psets (element + type)."""
    import ifcopenshell.util.element as ue

    try:
        qtos = ue.get_psets(ifc_element, qtos_only=True, should_inherit=True)
    except TypeError:
        # Older IfcOpenShell fallback without qtos_only/should_inherit kwargs
        all_psets = ue.get_psets(ifc_element)
        qtos = {
            name: values
            for name, values in all_psets.items()
            if "Quantit" in name or name.startswith("Qto_")
        }

    out: dict[str, Quantity] = {}
    for qto_name, props in qtos.items():
        if not isinstance(props, dict):
            continue
        source: Literal["base_qto", "other_qto"] = (
            "base_qto" if _is_base_qto_name(qto_name) else "other_qto"
        )
        for qname, val in props.items():
            if qname == "id" or not isinstance(val, (int, float)):
                continue
            _record_quantity(out, str(qname), float(val), scales, source, qto_name)
    return out


def _extract_qto_quantities(
    model: ParsedModel,
    qto_entity: StepEntity,
    scales: dict[str, float] | None = None,
) -> dict[str, Quantity]:
    """Extract quantities from an IfcElementQuantity STEP entity."""
    out: dict[str, Quantity] = {}
    active_scales = scales or {"m": 1.0, "m2": 1.0, "m3": 1.0, "kg": 1.0, "each": 1.0}
    qto_name = (
        _decode_step_string(str(qto_entity.args[2] or ""))
        if len(qto_entity.args) > 2
        else ""
    )
    source: Literal["base_qto", "other_qto"] = (
        "base_qto" if _is_base_qto_name(qto_name) else "other_qto"
    )
    qty_refs = (
        qto_entity.args[5]
        if len(qto_entity.args) > 5 and isinstance(qto_entity.args[5], list)
        else []
    )
    for ref in qty_refs:
        qent = model.get(ref)
        if not qent or not qent.args:
            continue
        qname = str(qent.args[0] or "")
        val = qent.args[3] if len(qent.args) > 3 else None
        if not isinstance(val, (int, float)):
            continue
        _record_quantity(out, qname, float(val), active_scales, source, qto_name)
    return out


def _compute_geometry_quantities(ifc_element: Any, model_hash: str | None) -> dict[str, Quantity]:
    """Order 3 fallback: compute net volume / area via ifcopenshell.geom, cached by hash."""
    global_id = str(getattr(ifc_element, "GlobalId", "") or "")
    cache_key = hashlib.sha256(f"{model_hash or ''}:{global_id}".encode("utf-8")).hexdigest()
    if cache_key in _GEOM_CACHE:
        return dict(_GEOM_CACHE[cache_key])

    out: dict[str, Quantity] = {}
    try:
        import ifcopenshell.geom
        import ifcopenshell.util.shape as us

        settings = ifcopenshell.geom.settings()
        settings.set(settings.USE_WORLD_COORDS, True)
        shape = ifcopenshell.geom.create_shape(settings, ifc_element)
        vol = us.get_volume(shape.geometry)
        area = us.get_area(shape.geometry)
        if isinstance(vol, (int, float)) and vol > 0:
            out["volume"] = Quantity(
                value=round(float(vol), 6),
                unit="m3",
                source="geometry",
                net_or_gross="net",
                set_name="ifcopenshell.geom",
            )
        if isinstance(area, (int, float)) and area > 0:
            out["area"] = Quantity(
                value=round(float(area), 6),
                unit="m2",
                source="geometry",
                net_or_gross="net",
                set_name="ifcopenshell.geom",
            )
    except Exception:
        pass

    _GEOM_CACHE[cache_key] = dict(out)
    return out


def extract_quantities(
    model: ParsedModel,
    element: StepEntity,
    *,
    ifc_model: Any | None = None,
    ifc_element: Any | None = None,
    model_hash: str | None = None,
) -> dict[str, Quantity]:
    """Resolve quantities for an element following Table 19 preference order."""
    quantities: dict[str, Quantity] = {}
    scales = _unit_scales(ifc_model)

    if ifc_element is not None:
        # Order 1 & 2 via IfcOpenShell (includes type-inherited Qto sets)
        quantities = _extract_from_ifcopenshell_qtos(ifc_element, scales)
    else:
        # Fallback to lightweight STEP parser
        eid_ref = f"#{element.eid}"
        for rel in model.by_type("IfcRelDefinesByProperties"):
            related = (
                rel.args[4]
                if len(rel.args) > 4 and isinstance(rel.args[4], list)
                else []
            )
            if eid_ref not in related:
                continue
            prop_def = model.get(rel.args[5] if len(rel.args) > 5 else None)
            if prop_def and prop_def.ifc_type == "IFCELEMENTQUANTITY":
                extracted = _extract_qto_quantities(model, prop_def, scales)
                for k, v in extracted.items():
                    if _should_replace(quantities.get(k), v):
                        quantities[k] = v

    # Order 3: geometry fallback via ifcopenshell.geom when no Qto quantities found
    if not quantities and ifc_element is not None:
        quantities = _compute_geometry_quantities(ifc_element, model_hash)

    # Window / door default count = 1.0 each when missing from Qto
    if element.ifc_type in ("IFCWINDOW", "IFCDOOR") and "count" not in quantities:
        quantities["count"] = Quantity(
            value=1.0,
            unit="each",
            source="geometry",
            net_or_gross="unknown",
        )

    return quantities
