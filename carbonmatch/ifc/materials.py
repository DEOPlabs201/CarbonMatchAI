"""Material resolution including layer, profile, constituent, and list forms (Section 6.5, Table 21)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from carbonmatch.config import cfg
from .parse import ParsedModel, StepEntity
from .quantities import Quantity


@dataclass
class ResolvedPortion:
    portion_index: int
    declared_material: str | None
    material_basis: Literal[
        "single", "layer_set", "profile_set", "constituent_set", "list", "none"
    ]
    quantities: dict[str, Quantity]
    warnings: list[str]


def _normalize_material_name(name: str | None) -> tuple[str | None, bool]:
    """Treat generic material names ('Default', 'Finish', etc.) as None (Section 6.8)."""
    if not name:
        return None, False
    cleaned = name.strip()
    if cleaned.lower() in cfg.generic_material_names:
        return None, True
    return cleaned, False


def _scale_quantities(
    quantities: dict[str, Quantity], fraction: float, layer_thickness: float | None = None
) -> dict[str, Quantity]:
    scaled: dict[str, Quantity] = {}
    for k, q in quantities.items():
        if k == "volume":
            scaled[k] = Quantity(
                value=round(q.value * fraction, 6),
                unit=q.unit,
                source=q.source,
                net_or_gross=q.net_or_gross,
                set_name=q.set_name,
            )
        else:
            scaled[k] = q
    # If volume wasn't present but area + layer_thickness are known, derive volume
    if "volume" not in scaled and "area" in scaled and layer_thickness is not None:
        scaled["volume"] = Quantity(
            value=round(scaled["area"].value * layer_thickness, 6),
            unit="m3",
            source="geometry",
            net_or_gross=scaled["area"].net_or_gross,
            set_name=scaled["area"].set_name,
        )
    return scaled


def _extract_profile_area(model: ParsedModel, profile_ent: StepEntity | None) -> float | None:
    """Return declared area (or simple rectangular/circular area) for apportionment."""
    if profile_ent is None:
        return None
    ptype = profile_ent.ifc_type
    args = profile_ent.args
    if ptype == "IFCRECTANGLEPROFILEDEF" and len(args) > 4:
        x, y = args[3], args[4]
        if isinstance(x, (int, float)) and isinstance(y, (int, float)) and x > 0 and y > 0:
            return float(x) * float(y)
    if ptype == "IFCCIRCLEPROFILEDEF" and len(args) > 3:
        r = args[3]
        if isinstance(r, (int, float)) and r > 0:
            return 3.141592653589793 * float(r) * float(r)
    return None


def resolve_materials(
    model: ParsedModel, element: StepEntity, quantities: dict[str, Quantity]
) -> list[ResolvedPortion]:
    """Resolve IfcRelAssociatesMaterial into one or more material portions (Table 21)."""
    eid_ref = f"#{element.eid}"
    mat_obj: StepEntity | None = None

    for rel in model.by_type("IfcRelAssociatesMaterial"):
        related = rel.args[4] if len(rel.args) > 4 and isinstance(rel.args[4], list) else []
        if eid_ref in related:
            mat_obj = model.get(rel.args[5] if len(rel.args) > 5 else None)
            break

    if mat_obj is None:
        return [
            ResolvedPortion(
                portion_index=0,
                declared_material=None,
                material_basis="none",
                quantities=quantities,
                warnings=[],
            )
        ]

    # 1. Single IfcMaterial
    if mat_obj.ifc_type == "IFCMATERIAL":
        raw_name = str(mat_obj.args[0]) if mat_obj.args else None
        mat_name, was_generic = _normalize_material_name(raw_name)
        warns = [f"Generic material name '{raw_name}' treated as missing"] if was_generic else []
        return [
            ResolvedPortion(
                portion_index=0,
                declared_material=mat_name,
                material_basis="single" if mat_name else "none",
                quantities=quantities,
                warnings=warns,
            )
        ]

    # 2. IfcMaterialLayerSetUsage -> unwrap to IfcMaterialLayerSet
    if mat_obj.ifc_type == "IFCMATERIALLAYERSETUSAGE":
        mat_obj = model.get(mat_obj.args[0] if mat_obj.args else None)

    if mat_obj and mat_obj.ifc_type == "IFCMATERIALLAYERSET":
        layer_refs = mat_obj.args[0] if mat_obj.args and isinstance(mat_obj.args[0], list) else []
        layers: list[tuple[str | None, float]] = []
        for lref in layer_refs:
            lent = model.get(lref)
            if not lent:
                continue
            mat_ent = model.get(lent.args[0] if lent.args else None)
            mat_name_raw = str(mat_ent.args[0]) if mat_ent and mat_ent.args else None
            thickness = (
                float(lent.args[1])
                if len(lent.args) > 1 and isinstance(lent.args[1], (int, float))
                else 0.0
            )
            layers.append((mat_name_raw, thickness))

        total_thickness = sum(t for _, t in layers)
        if total_thickness <= 0:
            return [
                ResolvedPortion(
                    portion_index=i,
                    declared_material=_normalize_material_name(name)[0],
                    material_basis="layer_set",
                    quantities={},
                    warnings=[
                        "Layer set with zero or missing thicknesses; apportionment impossible"
                    ],
                )
                for i, (name, _) in enumerate(layers)
            ]

        portions: list[ResolvedPortion] = []
        for idx, (raw_name, thick) in enumerate(layers):
            norm_name, was_generic = _normalize_material_name(raw_name)
            frac = thick / total_thickness
            warns = [f"Generic layer material '{raw_name}'"] if was_generic else []
            portions.append(
                ResolvedPortion(
                    portion_index=idx,
                    declared_material=norm_name,
                    material_basis="layer_set",
                    quantities=_scale_quantities(quantities, frac, thick),
                    warnings=warns,
                )
            )
        return portions

    # 3. IfcMaterialProfileSetUsage -> unwrap to IfcMaterialProfileSet
    if mat_obj and mat_obj.ifc_type == "IFCMATERIALPROFILESETUSAGE":
        mat_obj = model.get(mat_obj.args[0] if mat_obj.args else None)

    if mat_obj and mat_obj.ifc_type == "IFCMATERIALPROFILESET":
        profile_refs = (
            mat_obj.args[2] if len(mat_obj.args) > 2 and isinstance(mat_obj.args[2], list) else []
        )
        profiles: list[tuple[str | None, float | None]] = []
        for pref in profile_refs:
            pent = model.get(pref)
            if not pent:
                continue
            mat_ent = model.get(pent.args[2] if len(pent.args) > 2 else None)
            raw_name = str(mat_ent.args[0]) if mat_ent and mat_ent.args else None
            profile_ent = model.get(pent.args[3] if len(pent.args) > 3 else None)
            profiles.append((raw_name, _extract_profile_area(model, profile_ent)))

        if not profiles:
            return [
                ResolvedPortion(
                    portion_index=0,
                    declared_material=None,
                    material_basis="profile_set",
                    quantities={},
                    warnings=["Empty IfcMaterialProfileSet; flagged for review"],
                )
            ]

        all_areas_present = all(area is not None and area > 0 for _, area in profiles)
        if all_areas_present:
            total_area = sum(area for _, area in profiles if area is not None)
            return [
                ResolvedPortion(
                    portion_index=idx,
                    declared_material=_normalize_material_name(raw_name)[0],
                    material_basis="profile_set",
                    quantities=_scale_quantities(quantities, (area or 0.0) / total_area),
                    warnings=(
                        [f"Generic profile material '{raw_name}'"]
                        if _normalize_material_name(raw_name)[1]
                        else []
                    ),
                )
                for idx, (raw_name, area) in enumerate(profiles)
            ]

        return [
            ResolvedPortion(
                portion_index=idx,
                declared_material=_normalize_material_name(raw_name)[0],
                material_basis="profile_set",
                quantities=quantities if len(profiles) == 1 else {},
                warnings=[
                    "Profile set missing profile area for apportionment; flagged for review"
                ],
            )
            for idx, (raw_name, _) in enumerate(profiles)
        ]

    # 4. IfcMaterialConstituentSet (IFC4)
    if mat_obj and mat_obj.ifc_type == "IFCMATERIALCONSTITUENTSET":
        const_refs = (
            mat_obj.args[2] if len(mat_obj.args) > 2 and isinstance(mat_obj.args[2], list) else []
        )
        constituents: list[tuple[str | None, float | None]] = []
        for cref in const_refs:
            cent = model.get(cref)
            if not cent:
                continue
            mat_ent = model.get(cent.args[2] if len(cent.args) > 2 else None)
            raw_name = str(mat_ent.args[0]) if mat_ent and mat_ent.args else None
            fraction = (
                float(cent.args[3])
                if len(cent.args) > 3 and isinstance(cent.args[3], (int, float))
                else None
            )
            constituents.append((raw_name, fraction))

        if not constituents:
            return [
                ResolvedPortion(
                    portion_index=0,
                    declared_material=None,
                    material_basis="constituent_set",
                    quantities={},
                    warnings=["Empty IfcMaterialConstituentSet; flagged for review"],
                )
            ]

        all_fractions_present = all(f is not None and f > 0 for _, f in constituents)
        total_frac = sum(f for _, f in constituents if f is not None) if all_fractions_present else 0.0
        if all_fractions_present and total_frac > 0:
            return [
                ResolvedPortion(
                    portion_index=idx,
                    declared_material=_normalize_material_name(raw_name)[0],
                    material_basis="constituent_set",
                    quantities=_scale_quantities(quantities, (frac or 0.0) / total_frac),
                    warnings=(
                        [f"Generic constituent material '{raw_name}'"]
                        if _normalize_material_name(raw_name)[1]
                        else []
                    ),
                )
                for idx, (raw_name, frac) in enumerate(constituents)
            ]

        return [
            ResolvedPortion(
                portion_index=idx,
                declared_material=_normalize_material_name(raw_name)[0],
                material_basis="constituent_set",
                quantities=quantities if len(constituents) == 1 else {},
                warnings=[
                    "Constituent set missing declared fractions; flagged for review"
                ],
            )
            for idx, (raw_name, _) in enumerate(constituents)
        ]

    # 5. IfcMaterialList (IFC2X3 / unordered list)
    if mat_obj and mat_obj.ifc_type == "IFCMATERIALLIST":
        mat_refs = (
            mat_obj.args[0] if mat_obj.args and isinstance(mat_obj.args[0], list) else []
        )
        materials: list[str | None] = []
        for mref in mat_refs:
            ment = model.get(mref)
            raw_name = str(ment.args[0]) if ment and ment.args else None
            materials.append(raw_name)

        if not materials:
            return [
                ResolvedPortion(
                    portion_index=0,
                    declared_material=None,
                    material_basis="list",
                    quantities={},
                    warnings=["Empty IfcMaterialList; flagged for review"],
                )
            ]

        return [
            ResolvedPortion(
                portion_index=idx,
                declared_material=_normalize_material_name(raw_name)[0],
                material_basis="list",
                quantities=quantities if len(materials) == 1 else {},
                warnings=[
                    "IfcMaterialList: apportionment unknown; flagged for review"
                ]
                + (
                    [f"Generic material name '{raw_name}' treated as missing"]
                    if _normalize_material_name(raw_name)[1]
                    else []
                ),
            )
            for idx, raw_name in enumerate(materials)
        ]

    # Fallback for any other unhandled association types
    return [
        ResolvedPortion(
            portion_index=0,
            declared_material=None,
            material_basis="none",
            quantities=quantities,
            warnings=[f"Unsupported material association type: {mat_obj.ifc_type}"],
        )
    ]
