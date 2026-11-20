/**
 * Persistent point records keep source coordinates separate from display geometry.
 */
export function pointRecord(item) {

    return {id: item.id, type: "point", name: item.name, groupId: item.groupId, visible: item.visible, coordinates: [...item.coordinates], crs: item.sourceCrs};

}

export function pointMetadata(record, position, crs) {

    const [x, y] = position;

    return {...record, sourceCrs: record.crs, crs, position: [x, y], bounds: [x, y, x, y]};

}

export function drawDocumentPoints(context, points, selectedIds, viewWest, viewNorth, resolution) {

    if (!points.length) return;

    context.save();

    for (const point of points) {

        const x = (point.position[0] - viewWest) / resolution;
        const y = (viewNorth - point.position[1]) / resolution;
        const selected = selectedIds.has(point.id);
        context.beginPath();
        context.arc(x, y, selected ? 7 : 5, 0, Math.PI * 2);
        context.fillStyle = "#c54326";
        context.fill();
        context.lineWidth = 2;
        context.strokeStyle = selected ? "#00cadd" : "#ffffff";
        context.stroke();

    }

    context.restore();

}
