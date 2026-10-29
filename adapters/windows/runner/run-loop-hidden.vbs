Option Explicit
Dim sh, result
Set sh = CreateObject("WScript.Shell")
sh.CurrentDirectory = "D:\qf_thin"
result = sh.Run("""D:\qf_thin\runner\loop_once.cmd""", 0, True)
WScript.Quit result
