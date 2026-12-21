"""Research reports as a download: the bundle ``orbital.reports`` makes (ADR 0013)."""

from __future__ import annotations

import re
from typing import Annotated

from fastapi import APIRouter, Body, Depends, Request, Response

from orbital.api.guards import problem, same_site_only
from orbital.api.sources import Database
from orbital.reports.build import build
from orbital.reports.bundle import to_zip
from orbital.reports.inputs import PopulationSpec, ReportError, SatelliteSpec, freeze

router = APIRouter(prefix="/v1", tags=["reports"], dependencies=[Depends(same_site_only)])


def folder_name(spec: SatelliteSpec | PopulationSpec) -> str:
    what = str(spec.norad_id) if isinstance(spec, SatelliteSpec) else spec.group
    words = re.sub(r"[^a-z0-9]+", "-", what.lower()).strip("-")
    stamp = f"-{spec.at:%Y%m%dT%H%M%SZ}" if spec.at else ""
    return f"orbital-report-{words}{stamp}"


@router.post(
    "/reports",
    operation_id="createReport",
    summary="A report as a zip: Markdown, CSV, figures and the inputs to make it again",
    response_class=Response,
    responses={
        200: {
            "content": {"application/zip": {"schema": {"type": "string", "format": "binary"}}},
            "description": "The report's folder, zipped. Nothing is kept on the server.",
        }
    },
)
def create_report(
    request: Request,
    conn: Database,
    spec: Annotated[SatelliteSpec | PopulationSpec, Body(discriminator="kind")],
) -> Response:
    try:
        inputs = freeze(spec, conn, request.app.state.data_dir)
        files = build(inputs)
    except ReportError as error:
        raise problem(422, "report_refused", str(error)) from error
    name = folder_name(inputs.recorded.report)
    return Response(
        to_zip(files, name),
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{name}.zip"'},
    )
