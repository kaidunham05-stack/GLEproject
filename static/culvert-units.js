/**
 * Display-unit conversions for the culvert workflow inputs.
 *
 * Mirrors aerial_viewer/culvert/units.py. The server converts every input to SI
 * before calculating; this module only converts field values when the user
 * toggles between US customary and SI so typed values keep their meaning.
 */
const METERS_PER_FOOT = 0.3048;
const SQUARE_METERS_PER_ACRE = 4046.8564224;
const SQUARE_METERS_PER_HECTARE = 10000;
const MILLIMETERS_PER_INCH = 25.4;

// SI-to-display factor and label for each quantity and unit system.
export const QUANTITIES = {
    length: {SI: ["m", 1], US: ["ft", 1 / METERS_PER_FOOT]},
    area: {SI: ["ha", 1 / SQUARE_METERS_PER_HECTARE], US: ["ac", 1 / SQUARE_METERS_PER_ACRE]},
    intensity: {SI: ["mm/h", 1], US: ["in/h", 1 / MILLIMETERS_PER_INCH]},
    depth: {SI: ["mm", 1], US: ["in", 1 / MILLIMETERS_PER_INCH]},
    hydraulic_radius: {SI: ["m", 1], US: ["ft", 1 / METERS_PER_FOOT]},
};

export function unitLabel(quantity, system) {

    return QUANTITIES[quantity][system][0];

}

export function convertValue(value, quantity, fromSystem, toSystem) {

    const number = Number(value);
    const blank = value === "" || value === null || value === undefined || !Number.isFinite(number);

    if (blank || fromSystem === toSystem) return value;

    const toSi = number / QUANTITIES[quantity][fromSystem][1];

    return toSi * QUANTITIES[quantity][toSystem][1];

}

/**
 * Round a converted value for display without losing meaningful precision.
 */
export function roundForInput(value) {

    if (typeof value !== "number") return value;

    return Number(value.toPrecision(6));

}

const CRS_UNITS_TO_METERS = {metre: 1, meter: 1, foot: METERS_PER_FOOT, "US survey foot": 1200 / 3937};

/**
 * Length of a traced line, from map CRS units to the display length unit.
 */
export function measuredLength(points, crsUnits, system) {

    const toMeters = CRS_UNITS_TO_METERS[crsUnits];

    if (toMeters === undefined) return null;

    const length = points.slice(1).reduce((sum, point, index) => sum + Math.hypot(point[0] - points[index][0], point[1] - points[index][1]), 0);

    return length * toMeters * QUANTITIES.length[system][1];

}

/**
 * Convert a planar area measured in map CRS units² to the display area unit.
 */
export function measuredArea(areaInMapUnits, crsUnits, system) {

    const toMeters = CRS_UNITS_TO_METERS[crsUnits];

    if (toMeters === undefined) return null;

    const squareMeters = areaInMapUnits * toMeters * toMeters;

    return squareMeters * QUANTITIES.area[system][1];

}
