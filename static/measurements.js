/**
 * Click-driven planar measurements in the map's projected coordinate units.
 */
function cross(a, b, c) {

    return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0]);

}

function segmentsIntersect(a, b, c, d) {

    const sides = [cross(a, b, c), cross(a, b, d), cross(c, d, a), cross(c, d, b)];
    const oppositeSides = sides[0] * sides[1] < 0 && sides[2] * sides[3] < 0;

    if (oppositeSides) return true;

    const onSegment = (start, end, point) => point[0] >= Math.min(start[0], end[0]) && point[0] <= Math.max(start[0], end[0]) && point[1] >= Math.min(start[1], end[1]) && point[1] <= Math.max(start[1], end[1]);

    return (sides[0] === 0 && onSegment(a, b, c)) || (sides[1] === 0 && onSegment(a, b, d)) || (sides[2] === 0 && onSegment(c, d, a)) || (sides[3] === 0 && onSegment(c, d, b));

}

export function simplePolygon(points) {

    const count = points.length;

    for (let index = 0; index < count; index++) {

        const a = points[index];
        const b = points[(index + 1) % count];
        const previous = points[(index + count - 1) % count];
        const backtracks = cross(previous, a, b) === 0 && (previous[0] - a[0]) * (b[0] - a[0]) + (previous[1] - a[1]) * (b[1] - a[1]) > 0;

        if (Math.hypot(a[0] - b[0], a[1] - b[1]) === 0 || backtracks) return false;

        for (let other = index + 1; other < count; other++) {

            const adjacent = other === index + 1 || (index === 0 && other === count - 1);

            if (adjacent) continue;

            if (segmentsIntersect(a, b, points[other], points[(other + 1) % count])) return false;

        }

    }

    return true;

}

export function polygonArea(points) {

    const origin = points[0];
    let doubledArea = 0;

    for (let index = 1; index < points.length - 1; index++) {

        doubledArea += cross(origin, points[index], points[index + 1]);

    }

    return Math.abs(doubledArea) / 2;

}

export function circleThroughThree(points) {

    const [a, b, c] = points;
    const bx = b[0] - a[0];
    const by = b[1] - a[1];
    const cx = c[0] - a[0];
    const cy = c[1] - a[1];
    const determinant = 2 * (bx * cy - by * cx);
    const nearlyCollinear = Math.abs(determinant) <= 1e-10 * Math.hypot(bx, by) * Math.hypot(cx, cy);

    if (nearlyCollinear) return null;

    const bSquared = bx * bx + by * by;
    const cSquared = cx * cx + cy * cy;
    const x = (bSquared * cy - cSquared * by) / determinant;
    const y = (bx * cSquared - cx * bSquared) / determinant;

    return {center: [a[0] + x, a[1] + y], radius: Math.hypot(x, y)};

}

export class Measurement {

    constructor(type) {

        this.type = type;
        this.points = [];
        this.value = null;
        this.circle = null;
        this.closed = false;

    }

    add(point, closeTolerance = 0) {

        const finished = this.closed || (this.type === "radius" && this.points.length === 3);

        if (finished) {

            this.points = [];
            this.circle = null;
            this.value = null;
            this.closed = false;

        }

        const first = this.points[0];
        const closePolygon = this.type === "area" && this.points.length >= 3 && Math.hypot(point[0] - first[0], point[1] - first[1]) <= closeTolerance;

        if (closePolygon) {

            this.closed = true;

            return "";

        }

        const previousPoints = this.type === "distance" ? this.points.slice(-1) : this.points;
        const repeated = previousPoints.some((existing) => existing[0] === point[0] && existing[1] === point[1]);

        if (repeated) return "Choose a different point.";

        const candidate = [...this.points, [...point]];
        const invalidPolygon = this.type === "area" && candidate.length >= 3 && (!simplePolygon(candidate) || polygonArea(candidate) === 0);

        if (invalidPolygon) return "Area unchanged: polygon sides cannot cross, overlap, or touch. Choose another point.";

        let circle = null;

        if (this.type === "radius" && candidate.length === 3) {

            circle = circleThroughThree(candidate);

            if (!circle) return "Choose a third point that is not collinear with the first two.";

        }

        this.points = candidate;

        if (this.type === "distance" && candidate.length >= 2) {

            const previous = candidate.at(-2);
            this.value = (this.value ?? 0) + Math.hypot(point[0] - previous[0], point[1] - previous[1]);

        } else if (this.type === "area" && candidate.length >= 3) {

            this.value = polygonArea(candidate);

        } else if (circle) {

            this.circle = circle;
            this.value = circle.radius;

        }

        return "";

    }

}

export function drawMeasurement(context, measurement, viewWest, viewNorth, resolution) {

    const screen = (point) => [(point[0] - viewWest) / resolution, (viewNorth - point[1]) / resolution];
    const points = measurement.points.map(screen);

    if (!points.length) return;

    context.save();
    context.lineWidth = 2;
    context.strokeStyle = "#176e96";
    context.fillStyle = "rgba(155, 220, 135, 0.35)";
    if (measurement.type !== "radius") {

        context.beginPath();
        context.moveTo(...points[0]);

        for (const point of points.slice(1)) {

            context.lineTo(...point);

        }

        if (measurement.type === "area" && points.length >= 3) {

            context.closePath();
            context.fill();

        }

        context.stroke();

    }

    if (measurement.circle) {

        const center = screen(measurement.circle.center);
        context.beginPath();
        context.arc(...center, measurement.circle.radius / resolution, 0, Math.PI * 2);
        context.stroke();

    }

    for (const point of points) {

        context.beginPath();
        context.arc(...point, 4, 0, Math.PI * 2);
        context.fillStyle = "#ffffff";
        context.fill();
        context.stroke();

    }

    context.restore();

}
