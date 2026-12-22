$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$asTask = [System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
    $_.Name -eq 'AsTask' -and $_.IsGenericMethod -and $_.GetParameters().Count -eq 1 -and
    $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1'
} | Select-Object -First 1
function Wait-OcrResult($operation, [Type]$resultType) {
    $task = $asTask.MakeGenericMethod($resultType).Invoke($null, @($operation))
    $task.GetAwaiter().GetResult()
}
$null = [Windows.Storage.Streams.IRandomAccessStream,Windows.Storage.Streams,ContentType=WindowsRuntime]
$decoderType = [Windows.Graphics.Imaging.BitmapDecoder,Windows.Graphics.Imaging,ContentType=WindowsRuntime]
$bitmapType = [Windows.Graphics.Imaging.SoftwareBitmap,Windows.Graphics.Imaging,ContentType=WindowsRuntime]
$ocr = [Windows.Media.Ocr.OcrEngine,Windows.Foundation,ContentType=WindowsRuntime]::TryCreateFromUserProfileLanguages()
$resultType = [Windows.Media.Ocr.OcrResult,Windows.Foundation,ContentType=WindowsRuntime]
$bytes = [System.IO.File]::ReadAllBytes($env:SITARA_OCR_IMAGE)
$memStream = New-Object System.IO.MemoryStream (,$bytes)
try {
    $stream = [System.IO.WindowsRuntimeStreamExtensions]::AsRandomAccessStream($memStream)
    $decoder = Wait-OcrResult ($decoderType::CreateAsync($stream)) $decoderType
    $bitmap = Wait-OcrResult ($decoder.GetSoftwareBitmapAsync()) $bitmapType
    $result = Wait-OcrResult ($ocr.RecognizeAsync($bitmap)) $resultType
} finally {
    if ($memStream) { $memStream.Dispose() }
}
$elements = foreach ($line in $result.Lines) {
    foreach ($word in $line.Words) {
        $rect = $word.BoundingRect
        [PSCustomObject]@{
            text = $word.Text
            x = [int]$rect.X
            y = [int]$rect.Y
            w = [int]$rect.Width
            h = [int]$rect.Height
        }
    }
}
ConvertTo-Json -InputObject @($elements) -Compress
