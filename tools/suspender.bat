@echo off
REM Suspende (dorme) o computador imediatamente.
REM Chamado pelo JARVIS ao confirmar "suspender pc" (ver core/sistema.py).
REM
REM Obs.: se a hibernacao estiver ligada, "shutdown /h" hiberna em vez de
REM suspender. rundll32 abaixo forca a SUSPENSAO (standby).

rundll32.exe powrprof.dll,SetSuspendState 0,1,0
