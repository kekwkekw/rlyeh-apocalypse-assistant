param(
    [Parameter(Mandatory)][string]$AssemblyPath,
    [Parameter(Mandatory)][string]$CecilPath,
    [Parameter(Mandatory)][string]$OutputPath,
    [string]$Pattern = 'Rogue|Apocalypse|Blessing|Exceed|Node|Route|Floor|Artifact|Event|Shop'
)
$ErrorActionPreference = 'Stop'
# Metadata-only; no target assembly execution or game process attachment.
Add-Type -Path $CecilPath
$assembly = [Mono.Cecil.AssemblyDefinition]::ReadAssembly((Resolve-Path -LiteralPath $AssemblyPath).Path)
function Get-AllTypes($types) {
    foreach ($type in $types) {
        $type
        if ($type.HasNestedTypes) { Get-AllTypes $type.NestedTypes }
    }
}
try {
    $types = @(Get-AllTypes $assembly.MainModule.Types | Where-Object { $_.FullName -match $Pattern })
    $result = foreach ($type in $types) {
        [ordered]@{
            name = $type.FullName
            base = if ($type.BaseType) { $type.BaseType.FullName } else { $null }
            enum = $type.IsEnum
            interfaces = @($type.Interfaces | ForEach-Object { $_.InterfaceType.FullName })
            fields = @($type.Fields | Where-Object { $_.Name -notmatch '^Native(Field|Method)InfoPtr_' } | ForEach-Object {
                [ordered]@{ signature=$_.FullName; static=$_.IsStatic; constant=if($_.HasConstant){$_.Constant}else{$null} }
            })
            properties = @($type.Properties | ForEach-Object { $_.FullName })
            methods = @($type.Methods | Where-Object { $_.Name -notmatch '^(get_|set_)|^\.c?ctor$' } | ForEach-Object { $_.FullName })
        }
    }
    [ordered]@{
        sha256=(Get-FileHash -LiteralPath $AssemblyPath -Algorithm SHA256).Hash
        assembly=$assembly.Name.FullName
        note='Generated interop metadata. Signatures are verified; native bodies and runtime values are not.'
        count=$types.Count
        types=@($result)
    } | ConvertTo-Json -Depth 10 | Set-Content -LiteralPath $OutputPath -Encoding utf8
    Write-Output "Wrote $($types.Count) types to $OutputPath"
} finally { $assembly.Dispose() }
