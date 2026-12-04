function converti_timeseries(cartella)
%CONVERTI_TIMESERIES Converte in array i timeseries di tutti i .mat di una cartella e delle sottocartelle.
%
%   converti_timeseries              chiede la cartella (es. BL18_1_NN_mu02, con una sottocartella per manovra)
%   converti_timeseries(cartella)
%
%   Da lanciare una volta per cartella. Per ogni .mat che contiene timeseries:
%     - ogni timeseries X diventa l'array X (N x k double, una colonna per canale), anche dentro
%       struct, cell o Simulink Dataset;
%     - il tempo dei timeseries NON viene salvato: è allineato alla variabile time già presente nel file;
%     - le altre variabili restano come sono. I file senza timeseries non vengono riscritti.
%   All'avvio si sceglie se sovrascrivere i file o salvare una copia <nome>_array.mat accanto all'originale.
%
%   perf_compare legge direttamente il risultato (scheda Time series).

if nargin < 1 || isempty(cartella)
    cartella = uigetdir(pwd, 'Cartella con le manovre (sottocartelle con i .mat)');
    if isequal(cartella, 0)
        disp('Annullato.');
        return
    end
end

files = dir(fullfile(cartella, '**', '*.mat'));
nomiFile = {files.name};
files = files(~endsWith(nomiFile, '_array.mat') & ~endsWith(nomiFile, '.tmp.mat'));
if isempty(files)
    msgbox(sprintf('Nessun file .mat in\n%s', cartella), 'Converti timeseries');
    return
end

% controllo veloce (legge solo l'elenco delle variabili): file che possono contenere timeseries
daFare = false(numel(files), 1);
for i = 1:numel(files)
    try
        w = whos('-file', fullfile(files(i).folder, files(i).name));
        daFare(i) = any(ismember({w.class}, {'timeseries', 'struct', 'cell', 'Simulink.SimulationData.Dataset'}));
    catch
        daFare(i) = false;
    end
end
idx = find(daFare);
if isempty(idx)
    msgbox(sprintf('Nessun timeseries nei %d file .mat di\n%s', numel(files), cartella), 'Converti timeseries');
    return
end

scelta = questdlg(sprintf(['%d file .mat da controllare (su %d) in\n%s\n\n' ...
    'I timeseries verranno convertiti in array (senza il loro tempo). Come salvo i file?'], numel(idx), numel(files), cartella), ...
    'Converti timeseries', 'Sovrascrivi', 'Copia _array.mat', 'Annulla', 'Copia _array.mat');
if isempty(scelta) || strcmp(scelta, 'Annulla')
    disp('Annullato.');
    return
end
sovrascrivi = strcmp(scelta, 'Sovrascrivi');

wb = waitbar(0, 'Conversione…', 'Name', 'Converti timeseries');
nFile = 0;
nTs = 0;
errori = {};
for j = 1:numel(idx)
    f = fullfile(files(idx(j)).folder, files(idx(j)).name);
    if isvalid(wb)
        waitbar((j - 1) / numel(idx), wb, sprintf('%d/%d  %s', j, numel(idx), strrep(files(idx(j)).name, '_', '\_')));
    end
    try
        [S, n] = converti_file(f);
        if n == 0
            continue
        end
        if sovrascrivi
            out = f;
        else
            [p, nm] = fileparts(f);
            out = fullfile(p, [nm '_array.mat']);
        end
        salva(out, S);
        nFile = nFile + 1;
        nTs = nTs + n;
        fprintf('%s: %d timeseries convertiti -> %s\n', f, n, out);
    catch e
        errori{end + 1} = sprintf('%s: %s', f, e.message); %#ok<AGROW>
        fprintf(2, 'ERRORE %s: %s\n', f, e.message);
    end
end
if isvalid(wb)
    close(wb);
end

msg = sprintf('%d timeseries convertiti in %d file.', nTs, nFile);
if ~isempty(errori)
    msg = sprintf('%s\n\n%d errori (dettagli nella Command Window):\n%s', msg, numel(errori), ...
                  strjoin(errori(1:min(5, end)), newline));
end
disp(msg);
msgbox(msg, 'Converti timeseries');
end


function [S, n] = converti_file(f)
% Carica il file e converte i timeseries; n = quanti ne ha convertiti (0 = file da non riscrivere).
% Il tempo dei timeseries non viene salvato: è allineato alla variabile time già presente nel file.
S = load(f);
nomi = fieldnames(S);
n = 0;
for i = 1:numel(nomi)
    [v, m] = annidato(S.(nomi{i}));
    if m > 0
        S.(nomi{i}) = v;
        n = n + m;
    end
end
end


function [v, n] = annidato(x)
v = x;
n = 0;
if isa(x, 'timeseries')
    if isscalar(x)
        v = ts_dati(x);
        n = 1;
    else
        v = cell(size(x));
        for i = 1:numel(x)
            [v{i}, m] = annidato(x(i));
            n = n + m;
        end
    end
elseif isa(x, 'Simulink.SimulationData.Dataset')
    v = struct();
    for i = 1:x.numElements
        el = x.getElement(i);
        nm = matlab.lang.makeValidName(char(el.Name));
        if isempty(el.Name) || isfield(v, nm)
            nm = sprintf('el%d', i);
        end
        if isprop(el, 'Values')
            [v.(nm), m] = annidato(el.Values);
        else
            [v.(nm), m] = annidato(el);
        end
        n = n + m;
    end
elseif isstruct(x)
    f = fieldnames(x);
    for i = 1:numel(x)
        for j = 1:numel(f)
            [nv, m] = annidato(x(i).(f{j}));
            if m > 0
                v(i).(f{j}) = nv;
                n = n + m;
            end
        end
    end
elseif iscell(x)
    for i = 1:numel(x)
        [nv, m] = annidato(x{i});
        if m > 0
            v{i} = nv;
            n = n + m;
        end
    end
end
end


function d = ts_dati(x)
% Dati di un timeseries come array N x k (tempo sulla prima dimensione), senza il vettore tempo.
d = x.Data;
if ~x.IsTimeFirst
    d = permute(d, [ndims(d), 1:ndims(d) - 1]);
end
d = double(reshape(d, size(d, 1), []));
end


function salva(out, S)
% Salva tutte le variabili; prima in un file temporaneo, così un errore non rovina l'originale.
info = whos('S');
ver = '-v7';
if info.bytes > 1.9e9
    ver = '-v7.3';                  % oltre 2 GB serve il formato v7.3
end
tmp = [out '.tmp.mat'];
save(tmp, '-struct', 'S', ver);
movefile(tmp, out, 'f');
end
