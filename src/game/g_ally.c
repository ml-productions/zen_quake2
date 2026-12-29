/*
 * Part of zen_quake2 by Len Mudgett (ML Productions).
 * Support this work: https://www.patreon.com/cw/mlprod
 * Source: https://github.com/ml-productions/zen_quake2
 */

// g_ally.c -- the converter (a bolt that turns a monster into an ally that
// fights for the shooter) and the taser (two darts on wires that shock and
// stun whatever they stick in while the trigger is held).
//
// Author: Len Mudgett
//
// Allies carry AI_ALLY and have their owner set to the player who converted
// them.  The owner link makes the engine's traces skip ally <-> player, so
// you walk and shoot through your allies and they shoot through you.  T_Damage
// (g_combat.c) blocks damage between a player and their allies, and FindTarget
// (g_ai.c) routes allies here to pick hostile monsters instead of players.

#include "g_local.h"

#define ALLY_SIGHT_RANGE	1024
#define ALLY_FOLLOW_NEAR	160		// close enough to the owner: wander about
#define ALLY_FOLLOW_FAR		256		// idle ally further than this catches up
#define ALLY_HUNT_RANGE		3072	// goes looking for hostiles out of sight this far
#define ALLY_STUCK_TIME		2.0f	// hunting: progress check interval
#define ALLY_STUCK_DIST		48		// ... moved less than this means stuck
#define ALLY_SKIP_TIME		15.0f	// a target it got stuck on is ignored this long

#define TASER_RANGE			600		// dart reach
#define TASER_SNAP			750		// wires snap past this
#define TASER_DAMAGE		4		// per server frame while held
#define TASER_STUN			0.3f	// stun refreshed every frame while held


qboolean G_IsAlly (edict_t *ent)
{
	return ent && (ent->svflags & SVF_MONSTER)
		&& (ent->monsterinfo.aiflags & AI_ALLY) && ent->health > 0;
}

static const char *boss_monsters[] = {
	"monster_supertank", "monster_boss2", "monster_jorg", "monster_makron",
	"monster_boss3_stand", NULL
};

// bosses (and the wave-mode nemesis) are too strong to convert or stun
qboolean G_IsBoss (edict_t *ent)
{
	int		i;

	if (ent->monsterinfo.aiflags & AI_FEARLESS)
		return true;
	if (!ent->classname)
		return false;
	for (i = 0; boss_monsters[i]; i++)
		if (!strcmp (ent->classname, boss_monsters[i]))
			return true;
	return false;
}

/*
======================================================================

CONVERTER

======================================================================
*/

static void G_MakeAlly (edict_t *m, edict_t *leader)
{
	m->monsterinfo.aiflags &= ~(AI_STAND_GROUND | AI_TEMP_STAND_GROUND
		| AI_SOUND_TARGET | AI_COMBAT_POINT | AI_MEDIC | AI_SEARCHING
		| AI_LOST_SIGHT | AI_FALLBACK);
	m->monsterinfo.aiflags |= AI_ALLY;
	m->owner = leader;
	m->enemy = m->oldenemy = NULL;
	m->movetarget = NULL;
	m->goalentity = leader;
	m->combattarget = NULL;
	m->spawnflags &= ~1;		// ambush flag: no longer waiting for anyone
	m->monsterinfo.pausetime = 0;
	m->stun_time = 0;

	// it is out of the fight as far as the level is concerned: count the
	// kill now (Killed skips allies) and run the death triggers so a door
	// or objective waiting on this monster still opens
	level.killed_monsters++;
	if (coop->value && leader->client)
		leader->client->resp.score++;
	if (m->item)
	{
		Drop_Item (m, m->item);
		m->item = NULL;
	}
	if (m->deathtarget)
		m->target = m->deathtarget;
	if (m->target || m->killtarget)
		G_UseTargets (m, leader);
	m->target = m->deathtarget = m->killtarget = NULL;

	// anyone hunting it moves on (ai_checkattack sees no valid enemy)
	m->s.event = EV_PLAYER_TELEPORT;	// flash + sound on the convert
	if (m->monsterinfo.stand)
		m->monsterinfo.stand (m);
}

static void convert_touch (edict_t *self, edict_t *other, cplane_t *plane, csurface_t *surf)
{
	if (other == self->owner)
		return;

	if (surf && (surf->flags & SURF_SKY))
	{
		G_FreeEdict (self);
		return;
	}

	if (self->owner && self->owner->client)
		PlayerNoise (self->owner, self->s.origin, PNOISE_IMPACT);

	if ((other->svflags & SVF_MONSTER) && other->health > 0
		&& !(other->svflags & SVF_DEADMONSTER)
		&& !(other->monsterinfo.aiflags & (AI_ALLY | AI_GOOD_GUY))
		&& !G_IsBoss (other) && self->owner && self->owner->inuse)
	{
		G_MakeAlly (other, self->owner);
	}
	else
	{	// wall, boss, or someone already friendly: harmless green sparks
		gi.WriteByte (svc_temp_entity);
		gi.WriteByte (TE_BLASTER2);
		gi.WritePosition (self->s.origin);
		gi.WriteDir (plane ? plane->normal : vec3_origin);
		gi.multicast (self->s.origin, MULTICAST_PVS);
	}

	G_FreeEdict (self);
}

void fire_convert (edict_t *self, vec3_t start, vec3_t dir, int speed)
{
	edict_t	*bolt;
	trace_t	tr;

	VectorNormalize (dir);

	bolt = G_Spawn ();
	bolt->svflags = SVF_DEADMONSTER;	// see fire_blaster: no prediction clip
	VectorCopy (start, bolt->s.origin);
	VectorCopy (start, bolt->s.old_origin);
	vectoangles (dir, bolt->s.angles);
	VectorScale (dir, speed, bolt->velocity);
	bolt->movetype = MOVETYPE_FLYMISSILE;
	bolt->clipmask = MASK_SHOT;
	bolt->solid = SOLID_BBOX;
	// EF_BLASTER|EF_TRACKER is the client's green "blaster2" bolt + trail
	bolt->s.effects |= EF_BLASTER | EF_TRACKER | EF_COLOR_SHELL;
	bolt->s.renderfx |= RF_SHELL_GREEN;
	VectorClear (bolt->mins);
	VectorClear (bolt->maxs);
	bolt->s.modelindex = gi.modelindex ("models/objects/laser/tris.md2");
	bolt->s.sound = gi.soundindex ("misc/lasfly.wav");
	bolt->owner = self;
	bolt->touch = convert_touch;
	bolt->nextthink = level.time + 2;
	bolt->think = G_FreeEdict;
	bolt->classname = "convert_bolt";
	gi.linkentity (bolt);

	tr = gi.trace (self->s.origin, NULL, NULL, bolt->s.origin, bolt, MASK_SHOT);
	if (tr.fraction < 1.0)
	{
		VectorMA (bolt->s.origin, -10, dir, bolt->s.origin);
		bolt->touch (bolt, tr.ent, NULL, NULL);
	}
}

/*
======================================================================

ALLY AI

======================================================================
*/

static qboolean IsHostileMonster (edict_t *e)
{
	return e->inuse && (e->svflags & SVF_MONSTER) && e->health > 0
		&& !(e->svflags & SVF_DEADMONSTER)
		&& !(e->monsterinfo.aiflags & (AI_ALLY | AI_GOOD_GUY));
}

// an ally looks for the nearest visible hostile monster
qboolean Ally_FindTarget (edict_t *self)
{
	edict_t	*e, *best = NULL;
	float	bestd = ALLY_SIGHT_RANGE;
	vec3_t	v;
	int		i;

	for (i = (int)maxclients->value + 1; i < globals.num_edicts; i++)
	{
		e = &g_edicts[i];
		if (e == self || !IsHostileMonster (e))
			continue;
		VectorSubtract (e->s.origin, self->s.origin, v);
		if (VectorLength (v) >= bestd)
			continue;
		if (!visible (self, e))
			continue;
		bestd = VectorLength (v);
		best = e;
	}

	if (!best)
		return false;
	if (best == self->enemy)
		return true;

	self->enemy = best;
	self->monsterinfo.aiflags &= ~(AI_SOUND_TARGET | AI_SEARCHING);
	FoundTarget (self);
	if (self->monsterinfo.sight)
		self->monsterinfo.sight (self, self->enemy);
	return true;
}

static float LeaderDistance (edict_t *self)
{
	vec3_t	v;

	if (!self->owner || !self->owner->inuse || !self->owner->client
		|| self->owner->health <= 0)
		return 0;
	VectorSubtract (self->owner->s.origin, self->s.origin, v);
	return VectorLength (v);
}

static qboolean Ally_Skipped (edict_t *self, int num)
{
	int	j;

	for (j = 0; j < 3; j++)
		if (self->monsterinfo.ally_skip[j] == num
			&& level.time < self->monsterinfo.ally_skip_until[j])
			return true;
	return false;
}

// remember an unreachable target, overwriting the oldest entry
static void Ally_Skip (edict_t *self, int num)
{
	int	j, oldest = 0;

	for (j = 1; j < 3; j++)
		if (self->monsterinfo.ally_skip_until[j] < self->monsterinfo.ally_skip_until[oldest])
			oldest = j;
	self->monsterinfo.ally_skip[oldest] = num;
	self->monsterinfo.ally_skip_until[oldest] = level.time + ALLY_SKIP_TIME;
}

// nearest live hostile within ALLY_HUNT_RANGE, seen or not, skipping one it
// recently got stuck trying to reach
static edict_t *Ally_HuntTarget (edict_t *self)
{
	edict_t	*e, *best = NULL;
	float	bestd = ALLY_HUNT_RANGE, d;
	vec3_t	v;
	int		i;

	for (i = (int)maxclients->value + 1; i < globals.num_edicts; i++)
	{
		e = &g_edicts[i];
		if (e == self || !IsHostileMonster (e))
			continue;
		if (Ally_Skipped (self, i))
			continue;
		VectorSubtract (e->s.origin, self->s.origin, v);
		d = VectorLength (v);
		if (d < bestd)
		{
			bestd = d;
			best = e;
		}
	}
	return best;
}

/*
Ally_Hunt: nothing in view, so go looking.  Heads for the nearest hostile
even through walls (M_MoveToGoal steers round what it can); if it stops
making progress it gives that one up for a while and tries another.
Returns false when there is nobody left to hunt.
*/
qboolean Ally_Hunt (edict_t *self, float dist)
{
	edict_t	*t;
	vec3_t	v;

	if (!(self->monsterinfo.aiflags & AI_ALLY))
		return false;

	t = self->enemy;
	if (!t || !IsHostileMonster (t))
	{
		t = Ally_HuntTarget (self);
		if (!t)
		{
			self->enemy = NULL;
			return false;
		}
		self->monsterinfo.ally_check_time = 0;
	}

	if (level.time >= self->monsterinfo.ally_check_time)
	{
		VectorSubtract (self->s.origin, self->monsterinfo.ally_check_pos, v);
		if (self->monsterinfo.ally_check_time && VectorLength (v) < ALLY_STUCK_DIST)
		{	// wedged: leave this one and pick again next frame
			Ally_Skip (self, (int)(t - g_edicts));
			self->monsterinfo.ally_check_time = 0;
			self->enemy = NULL;
			return Ally_HuntTarget (self) != NULL;
		}
		VectorCopy (self->s.origin, self->monsterinfo.ally_check_pos);
		self->monsterinfo.ally_check_time = level.time + ALLY_STUCK_TIME;
	}

	self->enemy = t;
	self->goalentity = t;
	VectorSubtract (t->s.origin, self->s.origin, v);
	self->ideal_yaw = vectoyaw (v);
	if (dist)
		M_MoveToGoal (self, dist);
	return true;
}

// nobody to fight and the owner is close: mill about near them rather than
// stand still, turning when blocked or every couple of seconds
static void Ally_Wander (edict_t *self, float dist)
{
	vec3_t	v;

	if (level.time >= self->monsterinfo.ally_wander_time)
	{
		self->ideal_yaw = random () * 360;
		if (self->owner && self->owner->inuse && LeaderDistance (self) > ALLY_FOLLOW_NEAR * 0.6f)
		{	// drifting away: bend back toward the owner
			VectorSubtract (self->owner->s.origin, self->s.origin, v);
			self->ideal_yaw = vectoyaw (v) + crandom () * 70;
		}
		self->monsterinfo.ally_wander_time = level.time + 1.0f + 2.0f * random ();
	}
	M_ChangeYaw (self);
	if (dist && !M_walkmove (self, self->s.angles[YAW], dist))
		self->monsterinfo.ally_wander_time = 0;		// blocked: new heading
}

/*
Ally_Idle: hooked at the top of ai_stand and ai_walk.  Returns true when it
handled the frame.  An ally never waits: it attacks a hostile in view, goes
hunting one out of view, trots after the owner when left behind, and
otherwise wanders about near them.
*/
qboolean Ally_Idle (edict_t *self, float dist, qboolean walking)
{
	if (!(self->monsterinfo.aiflags & AI_ALLY))
		return false;

	if (Ally_FindTarget (self))
		return true;

	if (Ally_Hunt (self, 0) || LeaderDistance (self) > ALLY_FOLLOW_FAR)
	{
		if (!self->enemy)
			self->goalentity = self->owner;
		self->monsterinfo.pausetime = 0;
		self->monsterinfo.run (self);
		return true;
	}

	if (!walking && self->monsterinfo.walk)
	{
		self->monsterinfo.walk (self);	// standing about: get moving
		return true;
	}
	Ally_Wander (self, dist);
	return true;
}

/*
Ally_Follow: ai_run for an ally with nothing in view.  Hunt first; with no
hostiles left, chase the owner and switch to wandering once close.
*/
void Ally_Follow (edict_t *self, float dist)
{
	vec3_t	v;

	if (Ally_FindTarget (self))
		return;
	if (Ally_Hunt (self, dist))
		return;

	if (LeaderDistance (self) < ALLY_FOLLOW_NEAR)
	{
		self->goalentity = NULL;
		if (self->monsterinfo.walk)
			self->monsterinfo.walk (self);
		else
			Ally_Wander (self, dist);
		return;
	}

	self->goalentity = self->owner;
	VectorSubtract (self->owner->s.origin, self->s.origin, v);
	self->ideal_yaw = vectoyaw (v);
	M_MoveToGoal (self, dist);
}

/*
Hostile_SpotAlly: a hostile monster that sees an ally goes for it.  An idle
one takes any ally in view; one already after a player switches when it
can't see the player or the ally is clearly closer (the player becomes its
oldenemy, so it comes back once the ally is dead).  Staggered per entity so
each monster only scans twice a second.
*/
qboolean Hostile_SpotAlly (edict_t *self)
{
	edict_t	*e, *best = NULL;
	float	bestd = ALLY_SIGHT_RANGE, d;
	vec3_t	v;
	int		i;
	qboolean	awake;

	if (self->monsterinfo.aiflags & (AI_GOOD_GUY | AI_ALLY | AI_COMBAT_POINT))
		return false;
	if (self->enemy && !self->enemy->client)
		return false;		// already fighting a monster
	if ((level.framenum + (int)(self - g_edicts)) % 5)
		return false;

	awake = (self->enemy != NULL);
	if (awake && self->enemy->inuse && visible (self, self->enemy))
	{
		VectorSubtract (self->enemy->s.origin, self->s.origin, v);
		bestd = VectorLength (v) * 0.75f;
	}

	for (i = (int)maxclients->value + 1; i < globals.num_edicts; i++)
	{
		e = &g_edicts[i];
		if (!e->inuse || !G_IsAlly (e))
			continue;
		VectorSubtract (e->s.origin, self->s.origin, v);
		d = VectorLength (v);
		if (d >= bestd)
			continue;
		if (!awake && d > 300 && !infront (self, e))
			continue;		// a dozing monster only notices what's ahead
		if (!visible (self, e))
			continue;
		bestd = d;
		best = e;
	}

	if (!best)
		return false;

	if (awake)
		self->oldenemy = self->enemy;
	self->enemy = best;
	FoundTarget (self);
	if (!awake && self->monsterinfo.sight)
		self->monsterinfo.sight (self, self->enemy);
	return true;
}

/*
======================================================================

TASER

======================================================================
*/

static void Taser_Wire (vec3_t start, vec3_t end)
{
	gi.WriteByte (svc_temp_entity);
	gi.WriteByte (TE_TASER);
	gi.WritePosition (start);
	gi.WritePosition (end);
	gi.multicast (start, MULTICAST_PVS);
}

static qboolean Taserable (edict_t *e)
{
	return e && e->inuse && e->takedamage && e->health > 0
		&& ((e->svflags & SVF_MONSTER) || e->client);
}

// trigger pulled: both darts fly (hitscan, slightly spread)
void Taser_Shoot (edict_t *ent, vec3_t start, vec3_t forward, vec3_t right, vec3_t up)
{
	gclient_t	*cl = ent->client;
	vec3_t		dir[2], end, hit[2];
	trace_t		tr;
	edict_t		*target = NULL;
	int			i, stuck = -1;

	for (i = 0; i < 2; i++)
	{
		float	s = i ? -1.0f : 1.0f;

		VectorMA (forward, s * 0.025f, right, dir[i]);
		VectorMA (dir[i], s * 0.012f, up, dir[i]);
		VectorNormalize (dir[i]);
		VectorMA (start, TASER_RANGE, dir[i], end);
		tr = gi.trace (start, NULL, NULL, end, ent, MASK_SHOT);
		VectorCopy (tr.endpos, hit[i]);
		if (Taserable (tr.ent) && !target)
		{
			target = tr.ent;
			stuck = i;
		}
		else if (target && tr.ent == target)
			stuck = 2;		// both darts in the same body
	}

	gi.sound (ent, CHAN_WEAPON, gi.soundindex ("medic/medatck2.wav"), 1, ATTN_NORM, 0);
	PlayerNoise (ent, start, PNOISE_WEAPON);

	if (!target)
	{	// missed: the wires flick out and fall slack
		for (i = 0; i < 2; i++)
		{
			Taser_Wire (start, hit[i]);
			gi.WriteByte (svc_temp_entity);
			gi.WriteByte (TE_SPARKS);
			gi.WritePosition (hit[i]);
			gi.WriteDir (vec3_origin);
			gi.multicast (hit[i], MULTICAST_PVS);
		}
		cl->taser_target = NULL;
		return;
	}

	// remember where each dart sits relative to the target; a dart that
	// missed the body is pulled onto it a hand's width from the other one
	for (i = 0; i < 2; i++)
	{
		int	src = (stuck == 2) ? i : stuck;
		VectorSubtract (hit[src], target->s.origin, cl->taser_ofs[i]);
		if (stuck != 2 && i != stuck)
			cl->taser_ofs[i][2] -= 10;
	}
	cl->taser_target = target;
	cl->taser_drain = 0;
	gi.sound (target, CHAN_AUTO, gi.soundindex ("medic/medatck3.wav"), 1, ATTN_NORM, 0);
}

// trigger held: shock the target.  Returns false once the circuit breaks.
qboolean Taser_Maintain (edict_t *ent, vec3_t start, vec3_t forward)
{
	gclient_t	*cl = ent->client;
	edict_t		*t = cl->taser_target;
	vec3_t		pt[2], v;
	trace_t		tr;
	int			i, damage;

	if (!Taserable (t))
		return false;

	for (i = 0; i < 2; i++)
	{
		VectorAdd (t->s.origin, cl->taser_ofs[i], pt[i]);
		VectorSubtract (pt[i], start, v);
		if (VectorLength (v) > TASER_SNAP)
			return false;
		tr = gi.trace (start, NULL, NULL, pt[i], ent, MASK_SOLID);
		if (tr.fraction < 1.0f)
			return false;		// wire snagged on the world
	}

	// half a cell per frame (5 a second)
	if (!((int)dmflags->value & DF_INFINITE_AMMO) && (cl->taser_drain++ & 1))
	{
		if (cl->pers.inventory[cl->ammo_index] <= 0)
			return false;
		cl->pers.inventory[cl->ammo_index]--;
	}

	damage = TASER_DAMAGE;
	if (cl->quad_framenum > level.framenum)
		damage *= 4;
	T_Damage (t, ent, ent, forward, pt[0], vec3_origin, damage, 0,
		DAMAGE_ENERGY | DAMAGE_NO_KNOCKBACK, MOD_TASER);

	if (t->inuse && t->health > 0 && (t->svflags & SVF_MONSTER)
		&& !G_IsBoss (t) && !(t->monsterinfo.aiflags & AI_ALLY))
		t->stun_time = level.time + TASER_STUN;

	for (i = 0; i < 2; i++)
		Taser_Wire (start, pt[i]);

	cl->weapon_sound = gi.soundindex ("world/electro.wav");
	if (!(level.framenum & 3))
	{
		gi.WriteByte (svc_temp_entity);
		gi.WriteByte (TE_SPARKS);
		gi.WritePosition (pt[level.framenum & 4 ? 1 : 0]);
		gi.WriteDir (vec3_origin);
		gi.multicast (pt[0], MULTICAST_PVS);
	}
	return true;
}

void Taser_Release (edict_t *ent)
{
	if (ent->client->taser_target)
		gi.sound (ent, CHAN_WEAPON, gi.soundindex ("medic/medatck5.wav"), 1, ATTN_NORM, 0);
	ent->client->taser_target = NULL;
	ent->client->weapon_sound = 0;
}
