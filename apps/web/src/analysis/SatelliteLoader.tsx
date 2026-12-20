"use client";

import dynamic from "next/dynamic";

/** The satellite page runs in the browser only (it keeps the ground station in localStorage). */
export const SatelliteLoader = dynamic(() => import("./SatelliteView"), { ssr: false });
