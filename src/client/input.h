/*
Copyright (C) 1997-2001 Id Software, Inc.

This program is free software; you can redistribute it and/or
modify it under the terms of the GNU General Public License
as published by the Free Software Foundation; either version 2
of the License, or (at your option) any later version.

This program is distributed in the hope that it will be useful,
but WITHOUT ANY WARRANTY; without even the implied warranty of
MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  

See the GNU General Public License for more details.

You should have received a copy of the GNU General Public License
along with this program; if not, write to the Free Software
Foundation, Inc., 59 Temple Place - Suite 330, Boston, MA  02111-1307, USA.

*/
/*
 * Distributed as part of zen_quake2, a modified Quake II port by
 * Len Mudgett (ML Productions).
 * Support this work: https://www.patreon.com/cw/mlprod
 * Source: https://github.com/ml-productions/zen_quake2
 */
// input.h -- external (non-keyboard) input devices

void IN_Init (void);

void IN_Shutdown (void);

void IN_Commands (void);
// oportunity for devices to stick commands on the script buffer

void IN_Frame (void);

void IN_Move (usercmd_t *cmd);
// add additional movement on top of the keyboard move cmd

void IN_Activate (qboolean active);

// menu pointer while the mouse is free (menus/console): position in 2D
// virtual (viddef) coordinates; in_menu_seq bumps on every move, so menus
// can tell a real hover from a pointer that is just resting somewhere
extern int		in_menu_mx, in_menu_my;
extern unsigned	in_menu_seq;
