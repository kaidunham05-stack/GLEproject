/**
 * Draw streamed vector features; labels intentionally stay in the editing tables.
 */
export function featureBounds(feature) {

    const xs = feature.positions.map((point) => point[0]);
    const ys = feature.positions.map((point) => point[1]);

    return [Math.min(...xs), Math.min(...ys), Math.max(...xs), Math.max(...ys)];

}

export function drawFeatures(context, features, selection, viewWest, viewNorth, resolution, width = Infinity, height = Infinity) {

    if (!features.length) return;

    context.save();

    for (const feature of features) {

        const bounds = feature.bounds ?? featureBounds(feature);
        const margin = resolution * 14;
        const outside = bounds[2] < viewWest - margin || bounds[0] > viewWest + width * resolution + margin || bounds[3] < viewNorth - height * resolution - margin || bounds[1] > viewNorth + margin;

        if (outside) continue;

        const positions = feature.positions.map(([x, y]) => [(x - viewWest) / resolution, (viewNorth - y) / resolution]);
        const selected = selection.has(feature.id);
        context.strokeStyle = selected ? "#00cadd" : feature.color;
        context.lineWidth = selected ? feature.width + 2 : feature.width;
        context.beginPath();

        if (["point", "cluster"].includes(feature.type)) {

            const radius = feature.type === "cluster" ? Math.min(18, 7 + Math.log2(feature.clusterCount)) : selected ? 7 : 5;
            context.arc(...positions[0], radius, 0, Math.PI * 2);

            if (feature.fill !== "none") {

                context.fillStyle = feature.fill;
                context.fill();

            }

        } else {

            context.moveTo(...positions[0]);

            for (const position of positions.slice(1)) {

                context.lineTo(...position);

            }

        }

        context.stroke();

        if (feature.type === "cluster") {

            context.fillStyle = "#ffffff";
            context.font = "11px sans-serif";
            context.textAlign = "center";
            context.fillText(String(feature.clusterCount), positions[0][0], positions[0][1] + 4);

        }

    }

    context.restore();

}

export function featureAt(features, point, resolution) {

    for (const feature of [...features].reverse()) {

        const vertices = feature.positions;

        for (let index = 0; index < vertices.length; index++) {

            const start = vertices[index];
            const end = vertices[index + 1] ?? start;
            const dx = end[0] - start[0];
            const dy = end[1] - start[1];
            const lengthSquared = dx * dx + dy * dy;
            const fraction = lengthSquared ? Math.max(0, Math.min(1, ((point[0] - start[0]) * dx + (point[1] - start[1]) * dy) / lengthSquared)) : 0;
            const distance = Math.hypot(point[0] - start[0] - fraction * dx, point[1] - start[1] - fraction * dy);

            if (distance <= resolution * 8) return feature;

        }

    }

    return null;

}
