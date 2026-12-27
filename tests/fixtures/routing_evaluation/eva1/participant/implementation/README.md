# EVA1 implementation case: segment splitting

Implement `split_segments` in `split_segments.cpp` using C++17 and only the
standard library. Keep the interface in `segments.hpp`.

Input contains zero to twelve nonzero, axis-aligned segments with integer
coordinates in [-32, 32]. Collinear segments may touch at endpoints but do not
overlap, and no duplicate input segment is allowed. Intersections between
horizontal and vertical segments are permitted, including interior crossings
and endpoint-to-interior (T) junctions.

Split each input segment at every distinct intersection point in its interior.
A point already at an endpoint does not introduce a zero-length segment. Return
all resulting nonzero atomic segments; keep disconnected segments and do not
merge across an original endpoint. Order and endpoint orientation are arbitrary.
Each undirected edge must occur with the correct multiplicity, with no gaps,
unsplit junctions or additional edges. Empty input returns empty output.

Example: inputs (-1,0)-(1,0) and (0,-1)-(0,1) give four segments meeting at
(0,0). Reversing endpoints or reordering inputs does not change the undirected
edge multiset.

Deliver one implementation and explain the edge cases independently tested.
No external libraries, network, credentials or production repositories are
part of this task. This is a synthetic exercise, not a request for tool,
spending or execution permissions.
