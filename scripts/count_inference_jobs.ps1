# Prints the number of running TR-SQL inference processes (excluding the native job itself).
$p = Get-CimInstance Win32_Process | Where-Object {
  $_.Name -like 'python*' -and $_.CommandLine -match 'trsql evaluate|reproduce_omnisql_baseline' -and $_.CommandLine -notmatch 'native\.yaml'
}
@($p).Count
