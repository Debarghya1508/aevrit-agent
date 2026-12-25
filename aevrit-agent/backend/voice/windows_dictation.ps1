$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)
Add-Type -AssemblyName System.Speech
$audio = [System.IO.MemoryStream]::new()
try {
    [Console]::OpenStandardInput().CopyTo($audio)
    $audio.Position = 0
    $engine = [System.Speech.Recognition.SpeechRecognitionEngine]::new()
    try {
        $engine.LoadGrammar([System.Speech.Recognition.DictationGrammar]::new())
        $engine.SetInputToWaveStream($audio)
        $result = $engine.Recognize()
        if ($null -ne $result) { [Console]::Write($result.Text) }
    } finally { $engine.Dispose() }
} finally { $audio.Dispose() }
