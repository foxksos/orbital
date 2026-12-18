"use client";

import dynamic from "next/dynamic";

/** Loads the workbench in the browser only (WebGL, the URL and the clock live there). */
export const WorkbenchLoader = dynamic(() => import("./Workbench"), { ssr: false });
