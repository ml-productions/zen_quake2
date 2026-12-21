/*
 * Part of zen_quake2 by Len Mudgett (ML Productions).
 * Support this work: https://www.patreon.com/mlproductions
 * Source: https://github.com/ml-productions/zen_quake2
 */

/* crc.h */

void CRC_Init(unsigned short *crcvalue);
void CRC_ProcessByte(unsigned short *crcvalue, byte data);
unsigned short CRC_Value(unsigned short crcvalue);
unsigned short CRC_Block (byte *start, int count);
