"use client";

import dynamic from "next/dynamic";

/** The library runs in the browser only (it reads the URL for ?paper=). */
export const LibraryLoader = dynamic(() => import("./LibraryView"), { ssr: false });
