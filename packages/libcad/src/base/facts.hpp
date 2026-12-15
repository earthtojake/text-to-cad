// facts.hpp: the rules a part's facts are measured by, as switches the core and its profile read.
#pragma once

// The facts' rules, version 2 (cad's mesh.FACTS_VERSION): a part's shape read once for all its facts, its box the union
// of its faces' boxes, areas, centroids and volumes integrated adaptively to CAD_GPROP_EPS, and a face's checker
// verdict in the whole table only for a face its mesh left without triangles. -DCAD_FACTS_V1 measures version 1's rules
// (each answer its own read, the part's own optimal box, fixed Gauss points, every face checked).
#ifndef CAD_FACTS_V1
#define CAD_SHARED_PART
#define CAD_UNION_BOX
#ifndef CAD_GPROP_EPS
#define CAD_GPROP_EPS 1e-3
#endif
#define CAD_CHECK_UNMESHED
#endif
