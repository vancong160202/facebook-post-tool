# Reads text from images with the OCR built into Windows. Prints one JSON line per image.
param([Parameter(Mandatory)][string]$ListFile)
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = New-Object Text.UTF8Encoding $false
Add-Type -AssemblyName System.Runtime.WindowsRuntime
[void][Windows.Media.Ocr.OcrEngine, Windows.Foundation, ContentType = WindowsRuntime]
[void][Windows.Globalization.Language, Windows.Globalization, ContentType = WindowsRuntime]
[void][Windows.Storage.StorageFile, Windows.Storage, ContentType = WindowsRuntime]
[void][Windows.Graphics.Imaging.BitmapDecoder, Windows.Graphics, ContentType = WindowsRuntime]
$asTask = [WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
    $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1'
} | Select-Object -First 1
function Wait-Operation($operation, $type) {
    $task = $asTask.MakeGenericMethod($type).Invoke($null, @($operation))
    $task.Wait()
    $task.Result
}
$engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages()
if (-not $engine) { $engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromLanguage([Windows.Globalization.Language]::new('en-US')) }
if (-not $engine) { throw 'Windows has no OCR language installed' }

foreach ($path in [IO.File]::ReadAllLines($ListFile)) {
    $file = Wait-Operation ([Windows.Storage.StorageFile]::GetFileFromPathAsync($path)) ([Windows.Storage.StorageFile])
    $stream = Wait-Operation ($file.OpenReadAsync()) ([Windows.Storage.Streams.IRandomAccessStreamWithContentType])
    $decoder = Wait-Operation ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder])
    $words = New-Object Collections.ArrayList
    # Each size misses a few names that the others read. Windows refuses images over 10000 px.
    foreach ($scale in 1, 2, 1.5) {
        $longest = [Math]::Max($decoder.PixelWidth, $decoder.PixelHeight)
        $factor = [Math]::Min([double]$scale, 8000 / $longest)
        $transform = New-Object Windows.Graphics.Imaging.BitmapTransform
        $transform.ScaledWidth = [uint32]($decoder.PixelWidth * $factor)
        $transform.ScaledHeight = [uint32]($decoder.PixelHeight * $factor)
        $transform.InterpolationMode = 'Fant'
        $bitmap = Wait-Operation ($decoder.GetSoftwareBitmapAsync('Bgra8', 'Premultiplied', $transform, 'IgnoreExifOrientation', 'DoNotColorManage')) ([Windows.Graphics.Imaging.SoftwareBitmap])
        $result = Wait-Operation ($engine.RecognizeAsync($bitmap)) ([Windows.Media.Ocr.OcrResult])
        $line = 0
        foreach ($item in $result.Lines) {
            $line++
            foreach ($word in $item.Words) {
                $box = $word.BoundingRect
                [void]$words.Add(@($scale, $line, [int]($box.X / $factor), [int]($box.Y / $factor), [int]($box.Width / $factor), [int]($box.Height / $factor), $word.Text))
            }
        }
        $bitmap.Dispose()
    }
    $stream.Dispose()
    ConvertTo-Json -Compress -Depth 4 @{ path = $path; words = $words }
}
