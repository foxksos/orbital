"use client";

import dynamic from "next/dynamic";

/** Loads the mission workbench in the browser only. */
export const TransferLoader = dynamic(() => import("./TransferWorkbench"), { ssr: false });
