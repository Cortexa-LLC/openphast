PHAST Serial Interface Card   Rev 3.01

PHAST Messages

Message, data bytes Description  
1 Send Data
Uart[1] Uart to select for command
Data[ ] Data to send 
The data can be any data up to 80 bytes long.

2 Set Register
Uart[1] Uart to select for command
Register[1] Modem Register 0 - 7.
Data[1] New Value to load
This sets the designated uart register to the new value.

3 Get Settings
Uart[1] Uart to select for command
This causes the uart to return the current register settings.  See response 3.

5 Setup Port
Uart[1] Uart to select for command
Baud[2] Baud rate 
Params[1] Parity/Data bits/Stop bits
Char/Bytes[1] 0 = Send on Char, 1 = Send on # of bytes
Send[1] Char or #bytes needed to send a packet
Timeout[1] Milliseconds of quiet before sending a packet
Enable491[1] Changes the first output port to 491 operation.
This sets the serial card uart registers and parameters of operation.  The baud rate value is copied unmodified into the modem divisor latch register.  Common baud rates are as follows:
Baud rate
Baud[0]
Baud[1]

300
1
128

1200
0
96

2400
0
48

4800
0
24

9600
0
12

38400
0
3

 Params gets latched directly into the Line Control register (default [8, N, 1]=3), with bits functioning as follows:  Bit 1,0: 00=5 bits, 01=6 bits, 10=7 bits, 11=8 bits.  Bit 2: 0=1 stop bit, 1=1.5 or 2 stop bits.  Bit 3: Parity enable.  Bit 4: Even parity select.  The char/bytes flag tells whether to send a response whenever a certain character is received, or after a number of bytes has been received.  The character or number of bytes is set in the Send byte.  Timeout sends a packet (if one or more bytes were received) after the specified number of milliseconds even if the number of bytes or send character did not occur.  A timeout of 0 disables the feature.  When Enable491 is 0, Port 1 (Uart 0) works in standard RS-232 serial port mode.  When Enable491 is 1, Port 1 uses the 491 transceiver for half or full-duplex RS-485 communication using DB-9 pins 1=T+, 4=R+, 6=T-, 9=R-.  Only one mode can be active at a time.

6 Get Setup
This returns the current modem settings.


PHAST Responses

Message, data bytes Description  
2-3 Register Settings
Uart[1] Uart selected for command
Register[1] Uart Register 0 - 7.
Data[1] New Value to load
This sets the designated modem register to the new value.

4 Received Data
Uart[1] Uart to select for command
Data[ ] Data received.
This contains modem responses, as well as any received data.

5-6 Setup
Uart[1] Uart to select for command
Baud[2] Baud rate 
Params[1] Parity/Data bits/Stop bits
Char/Bytes[1] 0 = Send on Char, 1 = Send on # of bytes
Send[1] Char or #bytes needed to send a packet
Timeout[1] Milliseconds of quiet before sending a packet
Enable491[1] RS-232 or RS-485 mode on port 1.
These are the uart registers and parameters of operation.  See message 5 for complete details of this structure.   




PAGE  


PAGE  1
 FILENAME  \* MERGEFORMAT Serial  SAVEDATE  \* MERGEFORMAT 08/22/97 8:25 AM 



