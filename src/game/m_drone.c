/*
 * Part of zen_quake2 by Len Mudgett (ML Productions).
 * Support this work: https://www.patreon.com/cw/mlprod
 * Source: https://github.com/ml-productions/zen_quake2
 */

// m_drone.c -- the sentry drone: a floating Strogg gun drone built on the
// bottom of a human skull (gun clamped in its teeth) that hovers,
// strafes around its target firing three-shot blaster bursts, and when
// killed loses lift, spins down and blows up on impact (or when shot again
// on the way down).
//
// Model, skin and sounds are generated: tools/gen_drone_model.py and
// tools/gen_drone_sounds.py (models/monsters/drone, sound/drone).
//
// Author: Len Mudgett

#include "g_local.h"

// frame numbers -- must match tools/gen_drone_model.py
#define FRAME_stand01		0
#define FRAME_stand10		9
#define FRAME_run01			10
#define FRAME_run08			17
#define FRAME_attack01		18
#define FRAME_attack08		25
#define FRAME_pain01		26
#define FRAME_pain04		29
#define FRAME_death01		30
#define FRAME_death10		39

#define DRONE_BOLT_DAMAGE	6
#define DRONE_BOLT_SPEED	900
#define DRONE_CRASH_TIME	2.5f	// longest fall before it blows anyway
#define DRONE_BLAST_DAMAGE	40
#define DRONE_BLAST_RADIUS	100

static int	sound_sight;
static int	sound_idle;
static int	sound_fire;
static int	sound_pain;
static int	sound_death;

void drone_run (edict_t *self);
void drone_stand (edict_t *self);

void drone_sight (edict_t *self, edict_t *other)
{
	gi.sound (self, CHAN_VOICE, sound_sight, 1, ATTN_NORM, 0);
}

void drone_idle (edict_t *self)
{
	gi.sound (self, CHAN_VOICE, sound_idle, 1, ATTN_IDLE, 0);
}

// -------------------------------------------------------------------- moves

mframe_t drone_frames_stand [] =
{
	ai_stand, 0, NULL,
	ai_stand, 0, NULL,
	ai_stand, 0, NULL,
	ai_stand, 0, NULL,
	ai_stand, 0, NULL,
	ai_stand, 0, NULL,
	ai_stand, 0, NULL,
	ai_stand, 0, NULL,
	ai_stand, 0, NULL,
	ai_stand, 0, NULL
};
mmove_t drone_move_stand = {FRAME_stand01, FRAME_stand10, drone_frames_stand, NULL};

mframe_t drone_frames_walk [] =
{
	ai_walk, 5, NULL,
	ai_walk, 5, NULL,
	ai_walk, 5, NULL,
	ai_walk, 5, NULL,
	ai_walk, 5, NULL,
	ai_walk, 5, NULL,
	ai_walk, 5, NULL,
	ai_walk, 5, NULL,
	ai_walk, 5, NULL,
	ai_walk, 5, NULL
};
mmove_t drone_move_walk = {FRAME_stand01, FRAME_stand10, drone_frames_walk, NULL};

mframe_t drone_frames_run [] =
{
	ai_run, 12, NULL,
	ai_run, 12, NULL,
	ai_run, 12, NULL,
	ai_run, 12, NULL,
	ai_run, 12, NULL,
	ai_run, 12, NULL,
	ai_run, 12, NULL,
	ai_run, 12, NULL
};
mmove_t drone_move_run = {FRAME_run01, FRAME_run08, drone_frames_run, NULL};

void drone_stand (edict_t *self)
{
	self->monsterinfo.currentmove = &drone_move_stand;
}

void drone_walk (edict_t *self)
{
	self->monsterinfo.currentmove = &drone_move_walk;
}

void drone_run (edict_t *self)
{
	if (self->monsterinfo.aiflags & AI_STAND_GROUND)
		self->monsterinfo.currentmove = &drone_move_stand;
	else
		self->monsterinfo.currentmove = &drone_move_run;
}

// ------------------------------------------------------------------- attack

/*
drone_strafe: attack-frame AI. Keep facing the target (ai_charge) and slide
sideways around it; monsterinfo.lefty picks the side and flips when the
drone bumps into something.
*/
void drone_strafe (edict_t *self, float dist)
{
	float	yaw;

	ai_charge (self, 0);
	if (!dist)
		return;

	yaw = self->s.angles[YAW] + (self->monsterinfo.lefty ? 90 : -90);
	if (!M_walkmove (self, yaw, dist))
	{
		self->monsterinfo.lefty = !self->monsterinfo.lefty;
		yaw = self->s.angles[YAW] + (self->monsterinfo.lefty ? 90 : -90);
		M_walkmove (self, yaw, dist);
	}
}

void drone_fire (edict_t *self)
{
	vec3_t	forward, right, up, start, end, dir;

	if (!self->enemy || !self->enemy->inuse)
		return;

	// the barrel is clamped in the skull's teeth: muzzle 15 forward, 8 down
	AngleVectors (self->s.angles, forward, right, up);
	VectorMA (self->s.origin, 15, forward, start);
	VectorMA (start, -8, up, start);

	VectorCopy (self->enemy->s.origin, end);
	end[2] += self->enemy->viewheight;
	VectorSubtract (end, start, dir);
	VectorNormalize (dir);

	G_LeadTarget (self, start, dir, DRONE_BOLT_SPEED);
	fire_blaster (self, start, dir, DRONE_BOLT_DAMAGE, DRONE_BOLT_SPEED, EF_BLASTER, false);
	gi.sound (self, CHAN_WEAPON, sound_fire, 1, ATTN_NORM, 0);
}

mframe_t drone_frames_attack [] =
{
	drone_strafe, 6, NULL,
	drone_strafe, 6, NULL,
	drone_strafe, 6, drone_fire,
	drone_strafe, 6, NULL,
	drone_strafe, 6, drone_fire,
	drone_strafe, 6, NULL,
	drone_strafe, 6, drone_fire,
	drone_strafe, 6, NULL
};
mmove_t drone_move_attack = {FRAME_attack01, FRAME_attack08, drone_frames_attack, drone_run};

void drone_attack (edict_t *self)
{
	if (random () < 0.35f)
		self->monsterinfo.lefty = !self->monsterinfo.lefty;
	self->monsterinfo.currentmove = &drone_move_attack;
}

// --------------------------------------------------------------------- pain

mframe_t drone_frames_pain [] =
{
	ai_move, 0, NULL,
	ai_move, 0, NULL,
	ai_move, 0, NULL,
	ai_move, 0, NULL
};
mmove_t drone_move_pain = {FRAME_pain01, FRAME_pain04, drone_frames_pain, drone_run};

void drone_pain (edict_t *self, edict_t *other, float kick, int damage)
{
	if (level.time < self->pain_debounce_time)
		return;

	self->pain_debounce_time = level.time + 2;
	gi.sound (self, CHAN_VOICE, sound_pain, 1, ATTN_NORM, 0);
	if (skill->value == 3)
		return;		// no pain anims in nightmare
	self->monsterinfo.currentmove = &drone_move_pain;
}

// -------------------------------------------------------------------- death

static void drone_explode (edict_t *self)
{
	// stop taking damage first: the blast would otherwise hit the wreck
	// itself, re-enter drone_die and recurse until the stack overflows
	self->takedamage = DAMAGE_NO;
	T_RadiusDamage (self, self, DRONE_BLAST_DAMAGE, self, DRONE_BLAST_RADIUS, MOD_EXPLOSIVE);
	BecomeExplosion1 (self);
}

// falling: spin through the death frames, blow up on impact or timeout
static void drone_crash_think (edict_t *self)
{
	if (self->groundentity || level.time >= self->timestamp)
	{
		drone_explode (self);
		return;
	}
	if (self->s.frame < FRAME_death10)
		self->s.frame++;
	self->nextthink = level.time + FRAMETIME;
}

void drone_die (edict_t *self, edict_t *inflictor, edict_t *attacker, int damage, vec3_t point)
{
	if (self->deadflag == DEAD_DEAD)
	{	// shot again on the way down
		drone_explode (self);
		return;
	}

	gi.sound (self, CHAN_VOICE, sound_death, 1, ATTN_NORM, 0);
	self->deadflag = DEAD_DEAD;
	self->takedamage = DAMAGE_YES;
	self->s.sound = 0;				// thrusters cut out
	self->flags &= ~FL_FLY;
	self->movetype = MOVETYPE_TOSS;
	self->velocity[0] += crandom () * 60;
	self->velocity[1] += crandom () * 60;
	self->velocity[2] += 40;
	self->avelocity[YAW] = (random () < 0.5f ? -1 : 1) * (360 + random () * 180);
	self->s.frame = FRAME_death01;
	self->timestamp = level.time + DRONE_CRASH_TIME;
	self->think = drone_crash_think;
	self->nextthink = level.time + FRAMETIME;
	gi.linkentity (self);
}

// -------------------------------------------------------------------- spawn

/*QUAKED monster_drone (1 .5 0) (-14 -14 -13) (14 14 14) Ambush Trigger_Spawn Sight
Floating sentry drone: strafes and fires blaster bursts, crashes and explodes
when killed.
*/
void SP_monster_drone (edict_t *self)
{
	if (deathmatch->value)
	{
		G_FreeEdict (self);
		return;
	}

	sound_sight = gi.soundindex ("drone/sight.wav");
	sound_idle = gi.soundindex ("drone/idle.wav");
	sound_fire = gi.soundindex ("drone/fire.wav");
	sound_pain = gi.soundindex ("drone/pain.wav");
	sound_death = gi.soundindex ("drone/death.wav");

	self->s.modelindex = gi.modelindex ("models/monsters/drone/tris.md2");
	VectorSet (self->mins, -14, -14, -13);
	VectorSet (self->maxs, 14, 14, 14);
	self->movetype = MOVETYPE_STEP;
	self->solid = SOLID_BBOX;
	self->s.sound = gi.soundindex ("drone/hum.wav");

	self->health = 60;
	self->mass = 60;

	self->pain = drone_pain;
	self->die = drone_die;

	self->monsterinfo.stand = drone_stand;
	self->monsterinfo.walk = drone_walk;
	self->monsterinfo.run = drone_run;
	self->monsterinfo.attack = drone_attack;
	self->monsterinfo.sight = drone_sight;
	self->monsterinfo.idle = drone_idle;

	gi.linkentity (self);

	self->monsterinfo.currentmove = &drone_move_stand;
	self->monsterinfo.scale = 1.0f;

	flymonster_start (self);
}
