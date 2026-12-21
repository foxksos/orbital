"use client";

import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { createApiClient } from "@/lib/api/client";
import { type CompareRequest, type PropellantRequest, type Scenario, type SweepRequest } from "./scenario";

export type CompareResponse = Awaited<ReturnType<typeof compare>>;
export type PropellantResponse = Awaited<ReturnType<typeof propellant>>;
export type SweepResponse = Awaited<ReturnType<typeof sweep>>;
export type StrategyOutcome = CompareResponse["outcomes"][number];
export type TransferResult = NonNullable<StrategyOutcome["result"]>;

/** A 422 from the API: what was wrong, field by field. */
export class ValidationProblem extends Error {
  constructor(readonly details: { type: string; loc: (string | number)[]; msg: string }[]) {
    super(details.map((d) => d.msg).join(" "));
  }
}

function failure(status: number, error: unknown): Error {
  if (status === 422 && error && typeof error === "object" && "detail" in error) {
    const detail = (error as { detail: unknown }).detail;
    if (Array.isArray(detail)) return new ValidationProblem(detail as ValidationProblem["details"]);
  }
  return new Error(`The API answered HTTP ${status}.`);
}

async function compare(body: CompareRequest) {
  const { data, error, response } = await createApiClient().POST("/v1/maneuvers/compare", { body });
  if (data) return data;
  throw failure(response.status, error);
}

async function sweep(body: SweepRequest) {
  const { data, error, response } = await createApiClient().POST("/v1/maneuvers/bi-elliptic/sweep", {
    body,
  });
  if (data) return data;
  throw failure(response.status, error);
}

async function propellant(body: PropellantRequest) {
  const { data, error, response } = await createApiClient().POST("/v1/maneuvers/propellant", { body });
  if (data) return data;
  throw failure(response.status, error);
}

/** Propellant for the selected strategy's burns (null: nothing to burn yet). */
export function usePropellant(body: PropellantRequest | null) {
  return useQuery({
    queryKey: ["propellant", body],
    queryFn: () => propellant(body!),
    enabled: body !== null,
    placeholderData: keepPreviousData,
    retry: false,
    staleTime: Infinity,
  });
}

export function useCompare(body: CompareRequest) {
  return useQuery({
    queryKey: ["compare", body],
    queryFn: () => compare(body),
    placeholderData: keepPreviousData,
    retry: false,
    staleTime: Infinity,
  });
}

export function useSweep(body: SweepRequest) {
  return useQuery({
    queryKey: ["sweep", body],
    queryFn: () => sweep(body),
    placeholderData: keepPreviousData,
    retry: false,
    staleTime: Infinity,
  });
}

/** ``value``, once it has stopped changing for ``delayMs``. */
export function useDebounced<T>(value: T, delayMs: number): T {
  const [settled, setSettled] = useState(value);
  useEffect(() => {
    const timer = window.setTimeout(() => setSettled(value), delayMs);
    return () => window.clearTimeout(timer);
  }, [value, delayMs]);
  return settled;
}

const FIELD_BY_LOC: Record<string, keyof Scenario> = {
  "initial.radius_m": "fromAltitudeKm",
  "initial.inclination_deg": "fromInclinationDeg",
  "target.radius_m": "toAltitudeKm",
  "target.inclination_deg": "toInclinationDeg",
  raan_deg: "raanDeg",
  intermediate_radius_m: "rbKm",
  mass_kg: "massKg",
  isp_s: "ispS",
};

/**
 * Which scenario field an API error location points at, if any. Request errors
 * start with "body"; a strategy's own error in a comparison starts with
 * ["strategies", index] (for example the bi-elliptic r_b).
 */
export function fieldOf(loc: (string | number)[]): keyof Scenario | null {
  let parts = loc.filter((part) => part !== "body");
  if (parts[0] === "strategies" && typeof parts[1] === "number") parts = parts.slice(2);
  if (parts.some((part) => typeof part !== "string")) return null;
  return FIELD_BY_LOC[parts.join(".")] ?? null;
}
