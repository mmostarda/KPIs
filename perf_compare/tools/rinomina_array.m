function rinomina_array(cartella)
%RINOMINA_ARRAY Mette i file convertiti da converti_timeseries al posto degli originali.
%
%   rinomina_array              chiede la cartella (es. BL18_1_NN_mu02)
%   rinomina_array(cartella)
%
%   Nella cartella e in tutte le sottocartelle:
%     1. <nome>_Sensify.mat  ->  <nome>_Sensify_timeseries.mat   (originale con i timeseries, tenuto)
%     2. <nome>_array.mat    ->  <nome>.mat                       (versione con gli array)
%   Se al punto 2 esiste già <nome>.mat (es. il file principale), viene prima rinominato in
%   <nome>_timeseries.mat, così nessun file viene sovrascritto.
%   Prima di rinominare mostra quanti file cambiano e chiede conferma; l'elenco è nella Command Window.

if nargin < 1 || isempty(cartella)
    cartella = uigetdir(pwd, 'Cartella da cui partire (con le sottocartelle delle manovre)');
    if isequal(cartella, 0)
        disp('Annullato.');
        return
    end
end

files = dir(fullfile(cartella, '**', '*.mat'));
percorsi = fullfile({files.folder}, {files.name});
nomi = {files.name};

da = {};      % rinomine, nell'ordine in cui vanno fatte
a = {};
errori = {};

% 1. originali *_Sensify.mat -> *_Sensify_timeseries.mat
sens = find(endsWith(nomi, 'Sensify.mat', 'IgnoreCase', true));
for i = sens
    [p, n] = fileparts(percorsi{i});
    aggiungi(percorsi{i}, fullfile(p, [n '_timeseries.mat']));
end

% 2. *_array.mat -> nome senza _array (spostando prima l'eventuale file che occupa quel nome)
arr = find(endsWith(nomi, '_array.mat', 'IgnoreCase', true));
for i = arr
    [p, n] = fileparts(percorsi{i});
    dest = fullfile(p, [n(1:end - 6) '.mat']);
    liberato = any(strcmpi(da, dest));          % già rinominato al punto 1 (es. il _Sensify.mat)
    if isfile(dest) && ~liberato
        [~, nd] = fileparts(dest);
        aggiungi(dest, fullfile(p, [nd '_timeseries.mat']));
    end
    aggiungi(percorsi{i}, dest);
end

if isempty(da)
    msgbox(sprintf('Nessun file _array.mat o Sensify.mat in\n%s', cartella), 'Rinomina');
    return
end
fprintf('\nRinomine previste (%d):\n', numel(da));
for k = 1:numel(da)
    fprintf('  %s\n    -> %s\n', da{k}, a{k});
end
if ~isempty(errori)
    fprintf(2, '\nSaltati (%d):\n', numel(errori));
    fprintf(2, '  %s\n', errori{:});
end

scelta = questdlg(sprintf(['%d file da rinominare in\n%s\n\n' ...
    '%d Sensify.mat -> Sensify_timeseries.mat\n%d _array.mat -> senza _array\n\n' ...
    'Elenco completo nella Command Window. Procedo?'], numel(da), cartella, numel(sens), numel(arr)), ...
    'Rinomina', 'Rinomina', 'Annulla', 'Annulla');
if ~strcmp(scelta, 'Rinomina')
    disp('Annullato: nessun file rinominato.');
    return
end

fatti = 0;
for k = 1:numel(da)
    try
        if isfile(a{k})
            error('esiste già %s', a{k});
        end
        movefile(da{k}, a{k});
        fatti = fatti + 1;
    catch e
        errori{end + 1} = sprintf('%s: %s', da{k}, e.message); %#ok<AGROW>
        fprintf(2, 'ERRORE %s: %s\n', da{k}, e.message);
    end
end

msg = sprintf('%d file rinominati su %d.', fatti, numel(da));
if ~isempty(errori)
    msg = sprintf('%s\n\n%d problemi (dettagli nella Command Window):\n%s', msg, numel(errori), ...
                  strjoin(errori(1:min(5, end)), newline));
end
disp(msg);
msgbox(msg, 'Rinomina');

    function aggiungi(src, dst)
        % aggiunge una rinomina, saltandola se la destinazione è già occupata da un file che resta lì
        occupato = isfile(dst) && ~any(strcmpi(da, dst));
        if occupato || any(strcmpi(a, dst))
            errori{end + 1} = sprintf('%s: la destinazione %s esiste già', src, dst);
            return
        end
        da{end + 1} = src;
        a{end + 1} = dst;
    end
end
