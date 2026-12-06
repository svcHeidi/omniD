"""cardiacFOAM's tutorial records, aggregated into ``TUTORIAL_RECORDS`` for ``CardiacFoamPlugin.get_tutorial_records``.
Scanned by ``scripts/check-case-writes.py``: nothing here may import or call a writer.
"""

from __future__ import annotations

from omnidriver.core.tutorial_records import build_tutorial_record_catalog

from ..conformance_studies import STUDIES

from .niederer_2011 import BIDOMAIN_RECORD as _NIEDERER_2011_BIDOMAIN_RECORD
from .niederer_2011 import EIKONAL_RECORD as _NIEDERER_2011_EIKONAL_RECORD
from .niederer_2011 import RECORD as _NIEDERER_2011_RECORD
from .manufactured_eikonal_ecg import SHELL_RECORD as _MANUFACTURED_EIKONAL_SHELL_RECORD
from .manufactured_eikonal_ecg import RECORD as _MANUFACTURED_EIKONAL_ECG_RECORD
from .manufactured_eikonal_1d3d import RECORD as _MANUFACTURED_EIKONAL_1D3D_SPHERE_RECORD
from .restitution_curves import RECORD as _RESTITUTION_CURVES_RECORD
from .manufactured_bidomain import RECORD as _MANUFACTURED_BIDOMAIN_RECORD
from .manufactured_bidomain import SHELL_RECORD as _MANUFACTURED_BIDOMAIN_SHELL_RECORD
from .manufactured_bath_bidomain import RECORD as _MANUFACTURED_BATH_BIDOMAIN_RECORD
from .manufactured_bath_bidomain import SHELL_RECORD as _MANUFACTURED_BATH_BIDOMAIN_SHELL_RECORD
from .single_cell import RECORD as _SINGLE_CELL_RECORD
from .manufactured_monodomain_pseudo_ecg import RECORD as _MANUFACTURED_MONODOMAIN_PSEUDO_ECG_RECORD
from .manufactured_monodomain_pseudo_ecg import SHELL_RECORD as _MANUFACTURED_MONODOMAIN_SHELL_RECORD
from .cable_1d_restitution import RECORD as _CABLE_1D_RESTITUTION_RECORD
from .cable_1d_cv_convergence import RECORD as _CABLE_1D_CV_CONVERGENCE_RECORD
from .manufactured_monodomain_1d3d import RECORD as _MANUFACTURED_MONODOMAIN_1D3D_RECORD
from .manufactured_monodomain_1d3d import SHELL_RECORD as _MANUFACTURED_MONODOMAIN_1D3D_SHELL_RECORD
from .cable_1d_eikonal_cv import RECORD as _CABLE_1D_EIKONAL_CV_RECORD
from .ionic_heterogeneity import RECORD as _IONIC_HETEROGENEITY_RECORD
from .rotor_instability import RECORD as _ROTOR_INSTABILITY_RECORD
from .purkinje_restitution_2d import RECORDS as _PURKINJE_RESTITUTION_2D_RECORDS
from .manufactured_lead_field_ecg import RECORD as _MANUFACTURED_LEAD_FIELD_ECG_RECORD
from .manufactured_lead_field_ecg import SHELL_RECORD as _MANUFACTURED_LEAD_FIELD_ECG_SHELL_RECORD
from .idealized_heart import RECORDS as _IDEALIZED_HEART_RECORDS
from .idealized_torso import RECORD as _IDEALIZED_TORSO_RECORD

#: Built with build_tutorial_record_catalog, not a dict comprehension: two
#: records sharing a name are refused by name, not silently overwritten.
TUTORIAL_RECORDS = build_tutorial_record_catalog((
    _RESTITUTION_CURVES_RECORD,
    _MANUFACTURED_BIDOMAIN_RECORD,
    _MANUFACTURED_BIDOMAIN_SHELL_RECORD,
    _NIEDERER_2011_RECORD,
    _NIEDERER_2011_BIDOMAIN_RECORD,
    _MANUFACTURED_EIKONAL_SHELL_RECORD,
    _NIEDERER_2011_EIKONAL_RECORD,
    _MANUFACTURED_EIKONAL_ECG_RECORD,
    _MANUFACTURED_EIKONAL_1D3D_SPHERE_RECORD,
    _MANUFACTURED_BATH_BIDOMAIN_RECORD,
    _MANUFACTURED_BATH_BIDOMAIN_SHELL_RECORD,
    _SINGLE_CELL_RECORD,
    _MANUFACTURED_MONODOMAIN_PSEUDO_ECG_RECORD,
    _MANUFACTURED_MONODOMAIN_SHELL_RECORD,
    _CABLE_1D_RESTITUTION_RECORD,
    _CABLE_1D_CV_CONVERGENCE_RECORD,
    _MANUFACTURED_MONODOMAIN_1D3D_RECORD,
    _MANUFACTURED_MONODOMAIN_1D3D_SHELL_RECORD,
    _CABLE_1D_EIKONAL_CV_RECORD,
    _IONIC_HETEROGENEITY_RECORD,
    _ROTOR_INSTABILITY_RECORD,
    *_PURKINJE_RESTITUTION_2D_RECORDS,
    _MANUFACTURED_LEAD_FIELD_ECG_RECORD,
    _MANUFACTURED_LEAD_FIELD_ECG_SHELL_RECORD,
    *_IDEALIZED_HEART_RECORDS,
    _IDEALIZED_TORSO_RECORD,
), conformance=STUDIES)
