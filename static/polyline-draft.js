/**
 * Temporary polyline graphics: committed vertices and a live pointer segment only.
 */
export function drawPolylineDraft(context, vertices, pointer, viewWest, viewNorth, resolution) {

    if (!vertices.length) return;

    const positions = vertices.map(([x, y]) => [(x - viewWest) / resolution, (viewNorth - y) / resolution]);
    context.save();
    context.strokeStyle = "#176e96";
    context.fillStyle = "#ffffff";
    context.lineWidth = 2;
    context.beginPath();
    context.moveTo(...positions[0]);

    for (const position of positions.slice(1)) {

        context.lineTo(...position);

    }

    context.stroke();

    if (pointer) {

        const endpoint = [(pointer[0] - viewWest) / resolution, (viewNorth - pointer[1]) / resolution];
        context.setLineDash([6, 4]);
        context.beginPath();
        context.moveTo(...positions[positions.length - 1]);
        context.lineTo(...endpoint);
        context.stroke();
        context.setLineDash([]);

    }

    for (const position of positions) {

        context.beginPath();
        context.arc(...position, 4, 0, Math.PI * 2);
        context.fill();
        context.stroke();

    }

    context.restore();

}
