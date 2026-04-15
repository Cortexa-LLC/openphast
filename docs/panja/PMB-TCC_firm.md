PHAST Basic TV Manager Rev 3.04


PHAST To BTM Function IDs
________________________________________________________________
1  SEND_AMX

Send AMX format IR code.

Data[0] Valid bytes # of valid bytes to follow in this message.

Data[1] Control Byte
 Bits 0..3 Bit0 = Port1, Bit1 = Port2, Bit2 = Port3,
  Bit3 = Port4.  1 = enabled, 0 = disabled.
 Bit 4 Reserved
 Bit 5 Odd Number of Bits, 0 = False, 1 = True 
 Bit 6 Compression, 0 = None, 1 = Compressed
 Bit 7 Duration Mode, 0 = Timer, 1 = Counter 

Data[2] Carrier MSB  See AMX IR protocol for Carrier 
Data[3] Carrier LSB description.

Data[4] Duration MSB Holds time in milliseconds or repeat count
Data[5] Duration LSB depending on Bit 7 of Control Byte.

Data[6] Repeat Start MSB Index to start of uncompressed IR
Data[7] Repeat Start LSB repeat data.  Ignored if Duration = 0.
  Repeat Start is a 16 bit Index.

Data[8] Repeat End MSB Index to end of uncompressed IR
Data[9] Repeat End LSB repeat data.  Ignored if Duration = 0.
  Repeat End is a 16 bit Index.

Data[10..X] Compressed or Uncompressed IR Data.  X = maximum packet 
 length.

Compressed IR Format

Data[0] Number of unique entries in IR table (Size of IR table).  
 Valid range 1..16.

Data[1..(2..32)] IR table data.  Up to 16, 2 byte entries.

Data[(3..33)..X] Compressed IR data.  Each byte = 1 bit.  Each nibble is a 
 lookup index into IR table.  Last byte’s lower nibble is invalid  if Bit 5 of Control Byte is 1.  X = maximum packet length.

Acknowledge Responses, Error Codes

Data[0] If message was understood and no errors occurred, 0 will be  returned.  If not, one of the following error messages will be  returned.

 12 PORT_IN_USE
 16 GENERAL_BUFFER_ERROR
 24 INVALID_FORMAT
 27 COMP_BUFFER_ERROR

________________________________________________________________
2 STOP
 
Stops current operation.

Data[0] If non-zero, current IR operation will be killed.  FIFOs will be reset.

Acknowledge Response

Data[0] Holds new state of IR output (See Port State Definitions, page 9).

Note:  This function can also be used to cancel a Load or Flash Load operation.

________________________________________________________________
3 LOAD 

Allows transmission of IR codes that are longer in length than the maximum packet size permitted by Phastlink.

Packet format is similar to SEND_AMX message (Function #1) except that in each transmission there is an extra one byte code.  This code determines whether it is the beginning of the transmission, the middle or the end.

Data[0] Valid bytes # of valid bytes to follow in this message.

Data[1] 1 = BEGIN, 2 = ADD, 3 = END.
 To transmit a complete IR code both a “LOAD, BEGIN” and a
 “LOAD, END” must be sent, in numerical order.  Any number of “LOAD, ADD” messages may be sent in between.  When the “LOAD, END” is received the code will be processed and emitted.  Note: a function #2 message may be sent to cancel a Load operation in progress.

Data[2..] AMX format code, starting with Data[1], the Control byte.

Example:

Function Data[0] Data[1] Data[2..]

3 (LOAD) Packet Size 1 (BEGIN) Control, Carrier, etc.. (See Function #1)
3 (LOAD) Packet Size 2 (ADD) Data. 
3 (LOAD) Packet Size 3 (END) Data.

Acknowledge Responses, Error Codes

Data[0] If message was understood and no errors occurred, function
 type, 1 = BEGIN, 2 = ADD or 3 = END will be returned.  If not,  one of the following error messages will be returned.

 10 UNKNOWN_COMMAND
 12 PORT_IN_USE
 13 COMP_BUFFER_OVERFLOW
 14 DATA_BUFFER_OVERFLOW
 16 GENERAL_BUFFER_ERROR
 17 NOT_READY
 24 INVALID_FORMAT
 27 COMP_BUFFER_ERROR

________________________________________________________________
4 FLASH_LOAD

Stores IR codes or Network Messages in Flash memory.  Similar in format to LOAD and SEND_AMX functions.

Data[0] Valid bytes # of valid bytes to follow in this message.

Data[1] 1 = BEGIN, 2 = ADD, 3 = END, 4 = END_MACRO.
 If message is closed with “FLASH_LOAD, END”, Target IR  code will be overridden.  If message is closed with  “FLASH_LOAD, END_MACRO” Target IR code will be  overridden if it is a single IR code and appended if it has  already been defined as a macro.

Note:  Data bytes [2..5] should be provided only with the first (BEGIN) message.

Data[2] Target IR (IR code to be overridden or appended). 

Data[3] Special byte.
 Bit 0: 0 = Normal IR code or macro, 1 = alternating IR code.
 Bit 1: 0 = Nice IR stop, 1 = kill stop (clear fifos). 
Note: Macros should be allowed to end "nicely".  Other values may be used in the future for Network messages. 

Data[4] Code size MSByte.
Data[5] Code size LSByte.
 16 bit size of data to follow.

Data[6..X] IR code, formatted as in SEND_AMX function.  Can be in   multiple parts as in LOAD function.  Start with Control byte.

Note:  You must create a macro in a single sequence.  You cannot begin a macro, override a different code and then write again to the macro.  If you do you will lose what has already been written (Target IR must remain the same throughout the creation of a macro).  When an alternating IR code is specified using the special byte, a normal IR code must follow it.  This second, normal IR code will become the alternate IR code.  Alternate IR codes can be defined as part of a macro.  Macros are limited to count codes only, press and holds are not allowed.  Only 1 alternating code is feasible per macro.

Acknowledge Responses, Error Codes

Data[0] If message was understood and no errors occurred, function
 type, 1 = BEGIN, 2 = ADD, 3 = END or 4 = END_MACRO will  be returned.  If not, one of the following error messages will be  returned.

 10 UNKNOWN_COMMAND
 11 UNKNOWN_IR_VALUE  
 15 FLASH_BUFFER_ERROR
 17 NOT_READY
 18 NOT_ENOUGH_FREE_FLASH
 24 INVALID_FORMAT








________________________________________________________________
5 EMIT_RESIDENT

Causes specified IR code or Macro to be emitted.

Data[0] Target IR code.
Data[1] Duration override.
 0 = Emit code as it was stored.
1 = Emit until a STOP (function #2) is sent.  Valid only for single IR codes, not Macros.

Acknowledge Responses, Error Codes

Data[0] 0, if no errors occurred or…
 11 UNKNOWN_IR_VALUE
 12 PORT_IN_USE

________________________________________________________________
6 KILL_RESIDENT

Causes specified IR code to be “passed through”.  Flash memory that was in use by the specified IR code will not be recovered.

Data[0] Target IR code.

Note: Check to see if device times out when this function is called.

Acknowledge Responses, Error Codes

Data[0] 0, if no errors occurred or 11 = UNKNOWN_IR_VALUE.

________________________________________________________________
7 CHANGE_RESIDENT

Redefines the IR Code that will cause a pre-existing Resident Code or Macro to be emitted.

Data[0] Save old code.  If non-zero, old IR code will still emit resident code.
Data[1] Old IR code.
Data[2] New IR code

Note: Check to see if device times out when this function is called.  If “New IR code” points to a valid Code or Macro, Flash that was in use by that Code or Macro will be lost.

Acknowledge Responses, Error Codes

Data[0] 0, if no errors occurred or 11 = UNKNOWN_IR_VALUE.

________________________________________________________________
8 GET_RESIDENT

Causes BTM to return Resident Code or Macro Data to Phast System.

Data[0] Target code.

Note: See “BTM To PHAST Function IDs”,  function #41 for more information.  This function may cause BTM to send multiple messages.

Acknowledge Responses, Error Codes

Data[0] 0, if no errors occurred or...

 11 UNKNOWN_IR_VALUE
 17 NOT_READY
 28 GET_RESIDENT_ERROR

________________________________________________________________
9 CLEAR_FLASH

All resident IR codes will be deleted.  All Flash memory will become available.   Device will RESET!

________________________________________________________________
10 GET_FREE_FLASH

Returns the number of free bytes of Flash for both Codes and Macros.

Acknowledge Response

Data[0] MSByte free code Flash.
Data[1] LSByte free code Flash.
Data[2] MSByte free macro Flash.
Data[3] LSByte free macro Flash.






________________________________________________________________
11 SET_CARRIER

Sets carrier frequency to specified value.  Use mainly for debugging.

Data[0] Carrier MSB See AMX IR protocol for Carrier description.
Data[1] Carrier LSB

Acknowledge Response

Data[0] New Carrier MSB  See AMX IR protocol for Carrier description.
Data[1] New Carrier LSB

________________________________________________________________
12 SET_DIVISOR

Sets bit duration divisor to specified value.  Use mainly for debugging.

Data[0] Clock Divisor.  Valid range [2..15].  Default is 5.  Use 0 for inquiries.

Acknowledge Response

Data[0] New Clock Divisor or current Clock Divisor if 0 was sent. 

________________________________________________________________
13 SET_POLARITY

Sets Polarity of outputs.

Data[0] Change or Query.  If 0, the current settings will be returned.  If 1, new settings will made according to value in Data[1].

Data[1] New settings, if Data[0] is 1.  Don’t care if Data[0] is 0.
 Bit 0 = Port 1, Bit 1 = Port 2, Bit 2 = Port 3, Bit 3 = Port 4.

Acknowledge Response

Data[0] New or current port settings.







________________________________________________________________
20 SET_FLASH_SETTINGS

Allows Phast system to choose which IR “in” port to use and enable or disable LEDs. 

Data[0] 0 = Port A (Can).  1 = Port B (Xantec). 
Data[1] 0 = All leds disabled.  1 = All leds enabled.

Acknowledge Response

Data[0] LedsAB, used for debugging.
Data[1] New led setting.

________________________________________________________________
30 SET_CONTACT_MODE

Allows Phast system to choose fast or slow contact closure detection.

Data[0] If non-zero, fast mode will be enabled (As fast a 200ns). If zero,  normal contact detection will be used.  In normal mode (default)  noise is less of a problem.

Acknowledge Response

Data[0] New setting.



















BTM To PHAST Function IDs
________________________________________________________________
40 STATUS_UPDATE

Provides Phast system with BTM status.

Data[0] IRInFunction:  0 = INVALID
  1 = IR_START
  2 = IR_END    3 = START_RESIDENT
  4 = IR_END_RESIDENT

Data[1] IRInData Remote control button ID number.

Data[2] bIOChanged 0, if IO unchanged. 1, if new IO has occurred.

Data[3] CurrentIO Current IO.  Valid regardless of Data[2].
  0b0001 = Contact 1 bit.
  0b0010 = Contact 2 bit.
  0b0100 = Video sensor bit. 
  0b1000 = Switch bit.
 
Data[4] FlashStatus
 0 No new information. 
 20 FLASH_WRITE_DONE
 21 MACRO_BUFFER_OVERFLOW
 22 FLASH_BUFFER_OVERFLOW

Data[5] FULL_HFULL Fifo status flags for full and half full.  Debug info.
     Bit 0 = Fifo1 full, 0 = full.
     Bit 1 = Fifo2 full, 0 = full.
Bit 2 = Fifo3 full, 0 = full.
     Bit 3 = Fifo4 full, 0 = full.
     Bit 4 = Fifo1 half full, 0 = half full.
     Bit 5 = Fifo2 half full, 0 = half full.
     Bit 6 = Fifo3 half full, 0 = half full.
     Bit 7 = Fifo4 half full, 0 = half full.

Data[6] FIFO_STATUS Fifo empty status. Debug info.
     1 = empty, 0 = not empty. 




Data[7] bStateMessage 0, if Port state is unchanged, non-zero
otherwise.

Data[8] State 0,1, 2, 3, 4

Port state definitions:
0 = INVALID  Port is free.
1 = LOADING Port is in the process of building large IR code.
2 = READY  Port is ready to transmit.
3 = SENDING Port is sending.
4 = FINISH  Port is finishing IR transmission.
5 = DONE  Port is being readied for next code.

Data[9] Error  0 = No errors.
   25 = ALTERA_CONFIG_ERROR
   26 = FIFO_UNDERRUN_ERROR
   27 = COMP_BUFFER_ERROR
   28 = GET_RESIDENT_ERROR



























________________________________________________________________
41 RESIDENT_CODE_DATA

Returns specified resident data to Phast system.

Some IR codes and network messages will fit in a single Phast message.  Data that is too big to fit in a single message will be broken up into multiple messages.  Macro data will be sent one after another until all data has been sent.  To cancel an operation in progress send a STOP command (function #2).  Data will be sent in the following format.

Data[0] 0 = Complete message.
 1 = BEGIN
 2 = ADD
 3 = END

If Data[0] is 0 or 1...

Data[1] Special Byte.

Data[2] Total data size MSB.
Data[3] Total data size LSB.

Data[4..X] Resident data.

If Data[0] is 2 or 3…

Data[1..X] Resident data.

















________________________________________________________________
Error and status codes

10 UNKNOWN_COMMAND
11 UNKNOWN_IR_VALUE
12 PORT_IN_USE
13 COMP_BUFFER_OVERFLOW  (Compression buffer overflow)
14 DATA_BUFFER_OVERFLOW
15 FLASH_BUFFER_ERROR
16 GENERAL_BUFFER_ERROR
17 NOT_READY  (TCC is busy with other tasks)
18 NOT_ENOUGH_FREE_FLASH
20 FLASH_WRITE_DONE
21 MACRO_BUFFER_OVERFLOW
22 FLASH_BUFFER_OVERFLOW
23 RESIDENT_CODE_ERROR
24 INVALID_FORMAT
25 ALTERA_CONFIG_ERROR
FIFO_UNDERRUN_ERROR
27 COMP_BUFFER_ERROR (Compression buffer error)
28 GET_RESIDENT_ERROR

________________________________________________________________
Buffer sizes

Compressed IR code buffer size 500
IR code buffer size   2500
Flash Memory   8192 Multiples of Flash sector size, 64
Macro Memory   1024 Multiples of Flash sector size, 64
PAGE  


PAGE  1
 FILENAME  \* MERGEFORMAT PMB-TCC_firm  SAVEDATE  \* MERGEFORMAT 02/03/99 2:09 PM 



