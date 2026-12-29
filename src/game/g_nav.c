/*
 * Distributed as part of zen_quake2, a modified Quake II port by
 * Len Mudgett (ML Productions).
 * Support this work: https://www.patreon.com/cw/mlprod
 * Source: https://github.com/ml-productions/zen_quake2
 */
// g_nav.c -- a navigation graph for walking monsters, built at run time.
//
// Quake II maps carry no nav data, and id's chase code just steps toward
// the goal and tries a random compass direction when blocked, so monsters
// grind along walls.  This builds a node graph instead:
//
//   - at level start, nodes are dropped to the floor under spawn points,
//     items, path_corners and monster starts, and joined when a monster-
//     sized box can walk straight between them with floor all the way;
//   - while players walk around, breadcrumb nodes are dropped behind them
//     and joined in the order walked, so the stairs, doors and ledges they
//     use become routes (climbs made by jumping or riding a lift are only
//     linked downhill, since monsters can do neither).
//
// M_MoveToGoal (m_move.c) calls Nav_MoveToGoal first: a monster with a
// clear straight walk to its goal takes it, otherwise it runs A* over the
// graph and follows the nodes, skipping ahead whenever it can see a later
// one.  Blocked steps fan out from the wanted heading instead of picking a
// random direction.  ai_nav 0 brings back id's movement.

#include "g_local.h"

#define NAV_MAX_NODES	4096
#define NAV_MAX_LINKS	10
#define NAV_DROP_DIST	80		// a walking player leaves a node this far from the nearest
#define NAV_LINK_DIST	140		// longest link made by testing the geometry (grid diagonal + a bit)
#define NAV_WALK_LINK	220		// breadcrumbs further apart than this were a teleport
#define NAV_STEP		18		// same as STEPSIZE in m_move.c
#define NAV_REACH		28		// this close to a node (flat distance) counts as there
#define NAV_NEAR_RANGE	512		// how far to look for a node to get on or off the graph
#define NAV_REPATH		1.0f	// seconds between route refreshes while following one
#define NAV_GOAL_MOVED	160		// goal moved this far from where the route ends: refresh
#define NAV_GRID		96		// flood fill spacing
#define NAV_MAX_DROP	220		// flood fill links ledge drops up to this deep (one way)

typedef struct
{
	vec3_t	origin;				// hull centre (24 above the floor, like a player)
	int		nlinks;
	short	links[NAV_MAX_LINKS];
} navnode_t;

static navnode_t	nodes[NAV_MAX_NODES];
static int			num_nodes;
static int			nav_gen = 1;		// bumped on rebuild; older stored routes are dropped
static char			nav_map[MAX_QPATH];
static int			last_node[MAX_CLIENTS + 1];
static qboolean		airborne[MAX_CLIENTS + 1];	// left the ground since last_node

static vec3_t	hull_mins = {-16, -16, -24 + NAV_STEP};	// raised: steps don't block
static vec3_t	hull_maxs = {16, 16, 32};
static vec3_t	drop_mins = {-16, -16, -24};

qboolean SV_StepDirection (edict_t *ent, float yaw, float dist);

static float Distance (vec3_t a, vec3_t b)
{
	vec3_t	d;

	VectorSubtract (a, b, d);
	return VectorLength (d);
}

#define NAV_MASK	(MASK_MONSTERSOLID & ~CONTENTS_MONSTER)	// world, clips, doors

/*
==============================================================================

GEOMETRY TESTS

==============================================================================
*/

// solid floor not far under p (a hull centre), and not lava or slime
static qboolean Nav_FloorUnder (vec3_t p, float drop)
{
	vec3_t	end;
	trace_t	tr;

	VectorCopy (p, end);
	end[2] -= 24 + drop;
	tr = gi.trace (p, vec3_origin, vec3_origin, end, NULL, NAV_MASK);
	if (tr.startsolid || tr.fraction == 1.0f)
		return false;
	end[2] = tr.endpos[2] + 4;
	return !(gi.pointcontents (end) & (CONTENTS_LAVA | CONTENTS_SLIME));
}

// can a box walk the straight line a -> b?  Steps up to NAV_STEP are fine
// (the box is raised by that much), and there must be floor under the line
// every 32 units so it doesn't walk off a ledge.
static qboolean Nav_WalkClear (vec3_t a, vec3_t b, vec3_t mins, vec3_t maxs, edict_t *pass,
	qboolean floor_at_end)
{
	vec3_t	d, p;
	trace_t	tr;
	float	len, f;
	int		i, n;

	VectorSubtract (b, a, d);
	len = sqrt (d[0] * d[0] + d[1] * d[1]);
	if (d[2] > NAV_STEP + len * 1.05f)
		return false;		// steeper than 45 degree stairs
	if (-d[2] > NAV_STEP + len * 1.05f)
		return false;		// a drop: only breadcrumbs know it's survivable

	tr = gi.trace (a, mins, maxs, b, pass, NAV_MASK);
	if (tr.startsolid || tr.fraction < 1.0f)
		return false;

	n = (int)(len / 32);
	for (i = 1; i <= n; i++)
	{
		f = (float)i / (n + 1);
		VectorMA (a, f, d, p);
		if (!Nav_FloorUnder (p, NAV_STEP + 8))
			return false;
	}
	// a goal creature may be in the air (jumping, a trail point): skip it
	return !floor_at_end || Nav_FloorUnder (b, NAV_STEP + 8);
}

static qboolean Nav_Visible (vec3_t a, vec3_t b)
{
	trace_t	tr;

	tr = gi.trace (a, vec3_origin, vec3_origin, b, NULL, MASK_SOLID);
	return tr.fraction == 1.0f;
}

/*
==============================================================================

GRAPH

==============================================================================
*/

static void Nav_Link (int a, int b)
{
	navnode_t	*n = &nodes[a];
	int			i;

	if (a == b)
		return;
	for (i = 0; i < n->nlinks; i++)
		if (n->links[i] == b)
			return;
	if (n->nlinks < NAV_MAX_LINKS)
		n->links[n->nlinks++] = (short)b;
}

static int Nav_AddNode (vec3_t p)
{
	navnode_t	*n;
	vec3_t		d;
	int			i;

	if (num_nodes >= NAV_MAX_NODES)
		return -1;

	n = &nodes[num_nodes];
	VectorCopy (p, n->origin);
	n->nlinks = 0;

	for (i = 0; i < num_nodes; i++)
	{
		VectorSubtract (nodes[i].origin, p, d);
		if (fabs (d[2]) > NAV_STEP + 8 || VectorLength (d) > NAV_LINK_DIST)
			continue;
		if (!Nav_WalkClear (p, nodes[i].origin, hull_mins, hull_maxs, NULL, true))
			continue;
		Nav_Link (num_nodes, i);
		Nav_Link (i, num_nodes);
	}
	return num_nodes++;
}

// nearest node within range that is in plain view of p (|dz| limited, so a
// floor above or below doesn't count)
static int Nav_Nearest (vec3_t p, float range, float maxdz)
{
	int		best[8], i, j, k, count = 0;
	float	bestd[8], d;
	vec3_t	v;

	for (i = 0; i < num_nodes; i++)
	{
		VectorSubtract (nodes[i].origin, p, v);
		if (fabs (v[2]) > maxdz)
			continue;
		d = VectorLength (v);
		if (d > range)
			continue;
		// keep the 8 closest, sorted
		for (j = count; j > 0 && bestd[j - 1] > d; j--)
			;
		if (j >= 8)
			continue;
		if (count < 8)
			count++;
		for (k = count - 1; k > j; k--)
		{
			best[k] = best[k - 1];
			bestd[k] = bestd[k - 1];
		}
		best[j] = i;
		bestd[j] = d;
	}

	for (i = 0; i < count; i++)
		if (Nav_Visible (p, nodes[best[i]].origin))
			return best[i];
	return -1;
}

// player walked from a to b: link it, except climbs it jumped or rode
static void Nav_WalkLink (int a, int b, qboolean jumped)
{
	vec3_t	d;
	float	h;

	VectorSubtract (nodes[b].origin, nodes[a].origin, d);
	h = sqrt (d[0] * d[0] + d[1] * d[1]);
	if (VectorLength (d) > NAV_WALK_LINK)
		return;		// teleported

	if (jumped)
	{
		if (d[2] <= NAV_STEP)
			Nav_Link (a, b);		// level or dropping down
		if (-d[2] <= NAV_STEP)
			Nav_Link (b, a);
		return;
	}
	if (d[2] <= NAV_STEP + h)
		Nav_Link (a, b);
	if (-d[2] <= NAV_STEP + h)
		Nav_Link (b, a);
}

static void Nav_Seed (vec3_t org)
{
	vec3_t	start, end;
	trace_t	tr;
	int		i;

	VectorCopy (org, start);
	start[2] += 8;
	VectorCopy (org, end);
	end[2] -= 256;
	tr = gi.trace (start, drop_mins, hull_maxs, end, NULL, NAV_MASK);
	if (tr.startsolid || tr.allsolid || tr.fraction == 1.0f)
		return;
	for (i = 0; i < num_nodes; i++)
		if (Distance (nodes[i].origin, tr.endpos) < 48)
			return;		// already covered
	Nav_AddNode (tr.endpos);
}

static qboolean Nav_SeedClass (const char *c)
{
	static const char *prefix[] = {
		"info_player_", "path_corner", "point_combat", "item_", "weapon_",
		"ammo_", "monster_", "misc_teleporter_dest", NULL
	};
	int	i;

	for (i = 0; prefix[i]; i++)
		if (!Q_strncasecmp ((char *)c, (char *)prefix[i], (int)strlen (prefix[i])))
			return true;
	return false;
}

// doors a monster opens by walking into them: no targetname (not
// triggered), not shootable, not closed to monsters
static qboolean Nav_OpenableDoor (edict_t *e)
{
	if (!e->inuse || !e->classname || Q_strncasecmp (e->classname, "func_door", 9))
		return false;
	return !e->targetname && !e->health && !(e->spawnflags & 8);	// 8 = DOOR_NOMONSTER
}

static int Nav_NodeNear (vec3_t p, float r)
{
	int		i;
	vec3_t	d;

	for (i = 0; i < num_nodes; i++)
	{
		VectorSubtract (nodes[i].origin, p, d);
		if (fabs (d[2]) < 32 && sqrt (d[0] * d[0] + d[1] * d[1]) < r)
			return i;
	}
	return -1;
}

/*
Nav_Flood: grow the seeds over every floor they connect to.  Each node
probes 8 ways at NAV_GRID spacing: up (to clear stairs), across, then down
to the floor.  Level ground and stairs become two-way links through
Nav_AddNode; a ledge becomes a one-way drop.  The node list is its own
queue.
*/
static void Nav_Flood (void)
{
	static const float dirs[8][2] = {
		{1, 0}, {0.7071f, 0.7071f}, {0, 1}, {-0.7071f, 0.7071f},
		{-1, 0}, {-0.7071f, -0.7071f}, {0, -1}, {0.7071f, -0.7071f}
	};
	// lift heights tried in turn: a step, low stairs, a grid step of 45
	// degree stairs.  The lowest that works wins, so a high probe can't hop
	// a railing or land on a crate when plain floor was there.
	static const float lifts[3] = {NAV_STEP + 6, 56, NAV_GRID + 8};
	vec3_t	org, up, across, down, spot;
	trace_t	tr;
	int		head, k, h, n, kind;
	float	dz;

	for (head = 0; head < num_nodes && num_nodes < NAV_MAX_NODES; head++)
	{
		for (k = 0; k < 8 && num_nodes < NAV_MAX_NODES; k++)
		{
			VectorCopy (nodes[head].origin, org);
			kind = 0;		// 1 walk, 2 ledge drop

			for (h = 0; h < 3 && !kind; h++)
			{
				VectorCopy (org, up);
				up[2] += lifts[h];
				tr = gi.trace (org, drop_mins, hull_maxs, up, NULL, NAV_MASK);
				if (tr.startsolid)
					break;
				VectorCopy (tr.endpos, up);

				across[0] = up[0] + dirs[k][0] * NAV_GRID;
				across[1] = up[1] + dirs[k][1] * NAV_GRID;
				across[2] = up[2];
				tr = gi.trace (up, drop_mins, hull_maxs, across, NULL, NAV_MASK);
				if (tr.fraction < 1.0f)
					continue;		// wall at this height: try higher

				VectorCopy (across, down);
				down[2] -= lifts[h] + NAV_MAX_DROP;
				tr = gi.trace (across, drop_mins, hull_maxs, down, NULL, NAV_MASK);
				if (tr.startsolid || tr.fraction == 1.0f || tr.plane.normal[2] < 0.7f)
					break;			// bottomless, or too steep to stand on
				if (!Nav_FloorUnder (tr.endpos, 4))
					break;			// lava, slime

				dz = tr.endpos[2] - org[2];
				if (dz < -(NAV_STEP + 8))
					kind = 2;
				else if (Nav_WalkClear (org, tr.endpos, hull_mins, hull_maxs, NULL, true))
					kind = 1;
				if (kind)
					VectorCopy (tr.endpos, spot);
			}
			if (!kind)
				continue;

			n = Nav_NodeNear (spot, NAV_GRID * 0.6f);
			if (kind == 1)
			{	// level ground, a ramp or stairs: walkable both ways
				if (n < 0)
					Nav_AddNode (spot);		// links itself to its neighbours
				else
				{
					Nav_Link (head, n);
					Nav_Link (n, head);
				}
			}
			else
			{	// a ledge: drop down only
				if (n < 0)
					n = Nav_AddNode (spot);
				if (n >= 0)
					Nav_Link (head, n);
			}
		}
	}
}

void Nav_Init (void)
{
	edict_t	*e;
	int		i, links = 0;

	num_nodes = 0;
	nav_gen++;
	Com_sprintf (nav_map, sizeof (nav_map), "%s", level.mapname);
	for (i = 0; i <= MAX_CLIENTS; i++)
	{
		last_node[i] = -1;
		airborne[i] = false;
	}

	for (i = 1; i < globals.num_edicts; i++)
	{
		e = &g_edicts[i];
		if (!e->inuse || !e->classname || !Nav_SeedClass (e->classname))
			continue;
		Nav_Seed (e->s.origin);
	}

	// flood with touch-opened doors out of the way, so routes run through them
	for (i = 1; i < globals.num_edicts; i++)
		if (Nav_OpenableDoor (&g_edicts[i]))
			gi.unlinkentity (&g_edicts[i]);
	Nav_Flood ();
	for (i = 1; i < globals.num_edicts; i++)
		if (Nav_OpenableDoor (&g_edicts[i]))
			gi.linkentity (&g_edicts[i]);

	for (i = 0; i < num_nodes; i++)
		links += nodes[i].nlinks;
	gi.dprintf ("nav: %d nodes, %d links\n", num_nodes, links);
}

// breadcrumbs behind walking players
void Nav_RunFrame (void)
{
	edict_t	*ent;
	int		i, n;

	if (!ai_nav->value)
		return;
	if (strcmp (nav_map, level.mapname))
		Nav_Init ();	// first frame after a savegame load into another map

	for (i = 1; i <= maxclients->value && i <= MAX_CLIENTS; i++)
	{
		ent = &g_edicts[i];
		if (!ent->inuse || !ent->client || ent->health <= 0
			|| ent->movetype == MOVETYPE_NOCLIP)
		{
			last_node[i] = -1;
			continue;
		}
		if (!ent->groundentity)
		{
			airborne[i] = true;
			continue;
		}
		// only the world counts as floor: lifts and trains move away
		if (ent->groundentity != g_edicts || ent->waterlevel >= 2)
		{
			last_node[i] = -1;
			continue;
		}

		n = Nav_Nearest (ent->s.origin, NAV_DROP_DIST, 40);
		if (n < 0)
			n = Nav_AddNode (ent->s.origin);
		if (n < 0)
			continue;
		if (last_node[i] >= 0 && n != last_node[i])
			Nav_WalkLink (last_node[i], n, airborne[i]);
		if (n != last_node[i])
			airborne[i] = false;
		last_node[i] = n;
	}
}

/*
==============================================================================

ROUTES

==============================================================================
*/

static float	astar_g[NAV_MAX_NODES];
static short	astar_from[NAV_MAX_NODES];
static int		astar_seen[NAV_MAX_NODES];	// search id that touched this node
static byte		astar_closed[NAV_MAX_NODES];
static int		astar_id;

static int		heap_node[NAV_MAX_NODES * NAV_MAX_LINKS];
static float	heap_key[NAV_MAX_NODES * NAV_MAX_LINKS];
static int		heap_count;

static void Heap_Push (int n, float key)
{
	int	i = heap_count++, p;

	while (i > 0)
	{
		p = (i - 1) / 2;
		if (heap_key[p] <= key)
			break;
		heap_node[i] = heap_node[p];
		heap_key[i] = heap_key[p];
		i = p;
	}
	heap_node[i] = n;
	heap_key[i] = key;
}

static int Heap_Pop (void)
{
	int		top = heap_node[0], i = 0, c, last;
	float	key;

	last = --heap_count;
	key = heap_key[last];
	while ((c = 2 * i + 1) < heap_count)
	{
		if (c + 1 < heap_count && heap_key[c + 1] < heap_key[c])
			c++;
		if (key <= heap_key[c])
			break;
		heap_node[i] = heap_node[c];
		heap_key[i] = heap_key[c];
		i = c;
	}
	heap_node[i] = heap_node[last];
	heap_key[i] = key;
	return top;
}

// A* from start to goal; fills path (start first) and returns its length
static int Nav_AStar (int start, int goal, short *path, int maxlen)
{
	int		n, m, i, len;
	float	g;
	short	rev[NAV_MAX_NODES];

	astar_id++;
	heap_count = 0;
	astar_g[start] = 0;
	astar_from[start] = -1;
	astar_seen[start] = astar_id;
	astar_closed[start] = 0;
	Heap_Push (start, Distance (nodes[start].origin, nodes[goal].origin));

	while (heap_count)
	{
		n = Heap_Pop ();
		if (astar_closed[n])
			continue;
		astar_closed[n] = 1;
		if (n == goal)
			break;
		for (i = 0; i < nodes[n].nlinks; i++)
		{
			m = nodes[n].links[i];
			g = astar_g[n] + Distance (nodes[n].origin, nodes[m].origin);
			if (astar_seen[m] == astar_id && (astar_closed[m] || astar_g[m] <= g))
				continue;
			astar_seen[m] = astar_id;
			astar_closed[m] = 0;
			astar_g[m] = g;
			astar_from[m] = (short)n;
			if (heap_count < NAV_MAX_NODES * NAV_MAX_LINKS)
				Heap_Push (m, g + Distance (nodes[m].origin, nodes[goal].origin));
		}
	}

	if (astar_seen[goal] != astar_id || !astar_closed[goal])
		return 0;

	// walk back goal..start, then copy start-first; a long route keeps only
	// its first stretch (it is refreshed long before the end)
	len = 0;
	for (n = goal; n >= 0 && len < NAV_MAX_NODES; n = astar_from[n])
		rev[len++] = (short)n;
	for (i = 0; i < len && i < maxlen; i++)
		path[i] = rev[len - 1 - i];
	return i;
}

static qboolean Nav_FindPath (edict_t *ent, edict_t *goal)
{
	monsterinfo_t	*mi = &ent->monsterinfo;
	int				s, g, total, i;
	short			full[NAV_MAX_NODES];

	mi->nav_len = mi->nav_pos = 0;
	mi->nav_repath_time = level.time + NAV_REPATH + 0.5f * random ();
	VectorCopy (goal->s.origin, mi->nav_goal_pos);

	s = Nav_Nearest (ent->s.origin, NAV_NEAR_RANGE, 96);
	g = Nav_Nearest (goal->s.origin, NAV_NEAR_RANGE, 96);
	if (s < 0 || g < 0)
	{
		return false;
	}

	total = Nav_AStar (s, g, full, NAV_MAX_NODES);
	if (!total)
		return false;
	if (total > NAV_PATH_LEN)
		total = NAV_PATH_LEN;
	for (i = 0; i < total; i++)
		mi->nav_path[i] = full[i];
	mi->nav_len = total;
	return true;
}

/*
==============================================================================

MOVEMENT

==============================================================================
*/

// step along yaw; if blocked, fan out from it (30, 60, 90, 120 degrees)
// toward the side that worked last, instead of a random compass point
qboolean Nav_Steer (edict_t *ent, float yaw, float dist)
{
	int		k, side;

	if (SV_StepDirection (ent, yaw, dist))
		return true;
	side = ent->monsterinfo.nav_side ? 1 : -1;
	for (k = 1; k <= 4; k++)
	{
		if (SV_StepDirection (ent, anglemod (yaw + side * 30 * k), dist))
			return true;
		if (SV_StepDirection (ent, anglemod (yaw - side * 30 * k), dist))
		{
			ent->monsterinfo.nav_side = !ent->monsterinfo.nav_side;
			return true;
		}
	}
	ent->ideal_yaw = yaw;
	return false;
}

static float YawTo (edict_t *ent, vec3_t p)
{
	vec3_t	v;

	VectorSubtract (p, ent->s.origin, v);
	return vectoyaw (v);
}

/*
Nav_MoveToGoal: walking monsters only.  Returns false to let the caller
use id's movement (no graph yet, no route, flying/swimming, ai_nav 0).
*/
qboolean Nav_MoveToGoal (edict_t *ent, edict_t *goal, float dist)
{
	monsterinfo_t	*mi = &ent->monsterinfo;
	vec3_t			mins, v;
	navnode_t		*n;

	if (!ai_nav->value || !goal || !goal->inuse
		|| (ent->flags & (FL_FLY | FL_SWIM)))
		return false;
	if (strcmp (nav_map, level.mapname))
		Nav_Init ();
	if (mi->nav_gen != nav_gen)
	{
		mi->nav_gen = nav_gen;
		mi->nav_len = mi->nav_pos = 0;
		mi->nav_check_time = 0;
	}

	VectorCopy (ent->mins, mins);
	mins[2] += NAV_STEP;

	// a clear straight walk beats any route (checked a few times a second)
	if (level.time >= mi->nav_check_time)
	{
		mi->nav_direct = Nav_WalkClear (ent->s.origin, goal->s.origin, mins, ent->maxs, ent, false);
		mi->nav_check_time = level.time + 0.3f + 0.1f * random ();
		// while on a route, see if the node after next can be cut to
		if (!mi->nav_direct && mi->nav_pos + 1 < mi->nav_len
			&& Nav_WalkClear (ent->s.origin, nodes[mi->nav_path[mi->nav_pos + 1]].origin,
				mins, ent->maxs, ent, true))
			mi->nav_pos++;
	}
	if (mi->nav_direct)
	{
		mi->nav_len = mi->nav_pos = 0;
		return Nav_Steer (ent, YawTo (ent, goal->s.origin), dist);
	}

	if (num_nodes < 2)
		return false;

	VectorSubtract (goal->s.origin, mi->nav_goal_pos, v);
	if (level.time >= mi->nav_repath_time || VectorLength (v) > NAV_GOAL_MOVED)
	{
		if (!Nav_FindPath (ent, goal))
			return false;
	}
	if (!mi->nav_len)
		return false;		// no route last time: id's movement until the retry
	if (mi->nav_pos >= mi->nav_len)		// route walked: the goal is near
		return Nav_Steer (ent, YawTo (ent, goal->s.origin), dist);

	n = &nodes[mi->nav_path[mi->nav_pos]];
	VectorSubtract (n->origin, ent->s.origin, v);
	if (sqrt (v[0] * v[0] + v[1] * v[1]) < NAV_REACH + dist && fabs (v[2]) < 64)
	{
		mi->nav_pos++;
		if (mi->nav_pos >= mi->nav_len)
			return Nav_Steer (ent, YawTo (ent, goal->s.origin), dist);
		n = &nodes[mi->nav_path[mi->nav_pos]];
	}
	if (!Nav_Steer (ent, YawTo (ent, n->origin), dist))
		mi->nav_repath_time = 0;	// wedged on the way to this node: re-route
	return true;
}
