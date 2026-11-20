"""
Display-only vector generalization; source geometry is never changed.
"""

import json

from rasterio.warp import transform


def simplify_positions(points, tolerance):

    if len(points) < 3 or tolerance <= 0: return points

    keep = {0, len(points)-1}
    pending = [(0,len(points)-1)]

    while pending:

        start, end = pending.pop()
        a, b = points[start], points[end]
        dx, dy = b[0]-a[0], b[1]-a[1]
        squared = dx*dx+dy*dy
        farthest, maximum = None, tolerance*tolerance

        for index in range(start+1,end):

            point = points[index]
            fraction = max(0,min(1,((point[0]-a[0])*dx+(point[1]-a[1])*dy)/squared)) if squared else 0
            distance = (point[0]-a[0]-fraction*dx)**2+(point[1]-a[1]-fraction*dy)**2

            if distance > maximum: farthest, maximum = index, distance

        if farthest is not None:

            keep.add(farthest)
            pending.extend([(start,farthest),(farthest,end)])

    return [points[index] for index in sorted(keep)]


def cluster_points(connection, join, where, parameters, bounds, target, columns):

    west,south,east,north = bounds
    cell_x = max((east-west)/columns,1e-12)
    cell_y = max((north-south)/columns,1e-12)
    rows = connection.execute(f"SELECT f.group_id,min({columns}-1,max(0,cast((b.west-?)/? AS INTEGER))),min({columns}-1,max(0,cast((b.south-?)/? AS INTEGER))),count(*),avg((b.west+b.east)/2),avg((b.south+b.north)/2),min(f.data) FROM features f{join} WHERE {where} AND f.kind='point' GROUP BY 1,2,3 LIMIT 400", [west,cell_x,south,cell_y,*parameters]).fetchall()
    clusters = []

    for group, column, row, count, x, y, sample in rows:

        record = json.loads(sample)
        xs,ys = transform("EPSG:4326",target,[x],[y])
        record.pop("coordinates",None)
        record.update(type="cluster",id=f"cluster:{group}:{column}:{row}",clusterCount=count,positions=[[xs[0],ys[0]]],fill="#176e96",color="#ffffff")
        clusters.append(record)

    return clusters
