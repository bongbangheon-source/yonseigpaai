[CmdletBinding()]
param(
    [ValidateSet('Open', 'Inspect')]
    [string]$Action = 'Open',
    [ValidateSet('Home', 'Terms', 'Rules', 'Privacy')]
    [string]$Page = 'Home'
)

$ErrorActionPreference = 'Stop'
$repository = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..')).Path
$profile = $repository
foreach ($part in @('artifacts', 'private', 'everytime-edge', 'profile')) {
    $profile = Join-Path $profile $part
    if (Test-Path -LiteralPath $profile) {
        $directory = Get-Item -LiteralPath $profile -Force
        if (-not $directory.PSIsContainer -or ($directory.Attributes -band [IO.FileAttributes]::ReparsePoint)) {
            throw 'The dedicated browser profile must stay in a regular local directory.'
        }
    }
}

if ($Action -eq 'Open') {
    $edge = Join-Path ${env:ProgramFiles(x86)} 'Microsoft\Edge\Application\msedge.exe'
    if (-not (Test-Path -LiteralPath $edge -PathType Leaf)) {
        throw 'Microsoft Edge is not present at the Windows installation path.'
    }
    $pages = @{
        Home = 'https://everytime.kr/'
        Terms = 'https://everytime.kr/page/serviceagreement'
        Rules = 'https://everytime.kr/page/rules'
        Privacy = 'https://everytime.kr/page/privacy'
    }
    New-Item -ItemType Directory -Path $profile -Force | Out-Null
    Start-Process -FilePath $edge -ArgumentList @(
        ('--user-data-dir="{0}"' -f $profile), '--no-first-run', '--disable-sync', $pages[$Page]
    )
    return
}

Add-Type -AssemblyName UIAutomationClient,UIAutomationTypes
$owners = Get-CimInstance Win32_Process -Filter "Name='msedge.exe'" | Where-Object {
    $_.CommandLine -like "*$profile*" -and $_.CommandLine -notmatch '--type='
}
$labels = [System.Collections.Generic.HashSet[string]]::new()
$knownLabels = @(
    '강의평', '강의평가', '강의 평가', '시간표', '게시판', '로그아웃',
    '이용약관', '서비스 이용약관', '개인정보처리방침', '커뮤니티 이용규칙'
)
$windowCount = 0
$officialAddress = $false
foreach ($owner in $owners) {
    $process = Get-Process -Id $owner.ProcessId -ErrorAction SilentlyContinue
    if (-not $process -or $process.MainWindowHandle -eq [IntPtr]::Zero) {
        continue
    }
    $root = [Windows.Automation.AutomationElement]::FromHandle($process.MainWindowHandle)
    $windowCount++
    foreach ($label in $knownLabels) {
        $nameCondition = [Windows.Automation.PropertyCondition]::new(
            [Windows.Automation.AutomationElement]::NameProperty, $label
        )
        if ($root.FindFirst([Windows.Automation.TreeScope]::Descendants, $nameCondition)) {
            [void]$labels.Add($label)
        }
    }
    $editCondition = [Windows.Automation.PropertyCondition]::new(
        [Windows.Automation.AutomationElement]::ControlTypeProperty, [Windows.Automation.ControlType]::Edit
    )
    foreach ($element in $root.FindAll([Windows.Automation.TreeScope]::Descendants, $editCondition)) {
        try {
            if ($element.Current.AutomationId -eq 'addressEditBox' -or
                $element.Current.Name -match '^(주소.*검색|주소 표시줄|address and search bar)') {
                $value = $null
                if ($element.TryGetCurrentPattern([Windows.Automation.ValuePattern]::Pattern, [ref]$value)) {
                    $officialAddress = $officialAddress -or
                        $value.Current.Value -match '^(?:https://)?(?:account\.)?everytime\.kr(?:/|$)'
                }
            }
        }
        catch [Windows.Automation.ElementNotAvailableException] {
            continue
        }
    }
}

[ordered]@{
    project_windows = $windowCount
    official_address_observed = $officialAddress
    logout_link_observed = $labels.Contains('로그아웃')
    navigation_labels = @($labels | Sort-Object)
} | ConvertTo-Json -Compress
