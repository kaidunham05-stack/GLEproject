/**
 * Pure helpers for the land cover window's table, kept apart from the DOM so they can be unit tested.
 */
const SQUARE_METERS_PER_ACRE = 4046.8564224;

/**
 * Percentages to one decimal that add to exactly 100, for the workflow's land cover rows.
 * The rounding remainder goes to the largest row.
 *
 * @param {{landCover: string, percent: number}[]} rows Summary rows, largest first or not.
 * @returns {{landCover: string, percent: number}[]}
 */
export function workflowPercentages(rows) {

    const rounded = rows.map((row) => ({landCover: row.landCover, percent: Math.round(row.percent * 10) / 10}));

    if (!rounded.length) return rounded;

    const remainder = Math.round((100 - rounded.reduce((sum, row) => sum + row.percent, 0)) * 10) / 10;
    const largest = rounded.reduce((best, row) => row.percent > best.percent ? row : best, rounded[0]);
    largest.percent = Math.round((largest.percent + remainder) * 10) / 10;

    return rounded.filter((row) => row.percent > 0);

}

export function acres(squareMeters) {

    return squareMeters / SQUARE_METERS_PER_ACRE;

}
