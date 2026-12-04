function outFile = timeseries_to_struct(inFile, outFile)
%TIMESERIES_TO_STRUCT Converte timeseries, Simulink Dataset e timetable di un .mat in struct.
%   Serve a perf_compare quando la libreria Python mat-io non è installata o non riesce a leggere
%   gli oggetti MATLAB. Ogni timeseries X diventa X.time + X.signals.values (formato Simulink
%   "Structure with time"), che perf_compare legge direttamente.
%
%   timeseries_to_struct('manovra.mat')              crea manovra_struct.mat nella stessa cartella
%   timeseries_to_struct('manovra.mat', 'out.mat')
%
%   Per una cartella intera di manovre:
%     f = dir(fullfile(cartella, '**', '*.mat'));
%     for i = 1:numel(f), timeseries_to_struct(fullfile(f(i).folder, f(i).name)); end

if nargin < 2
    [p, n] = fileparts(inFile);
    outFile = fullfile(p, [n '_struct.mat']);
end
S = load(inFile);
names = fieldnames(S);
out = struct();
for i = 1:numel(names)
    out.(names{i}) = conv(S.(names{i}));
end
save(outFile, '-struct', 'out', '-v7');
end

function v = conv(x)
if isa(x, 'timeseries')
    if numel(x) == 1
        d = x.Data;
        if ~x.IsTimeFirst                       % tempo nell'ultima dimensione: portalo in testa
            d = permute(d, [ndims(d), 1:ndims(d) - 1]);
        end
        d = reshape(d, size(d, 1), []);
        v = struct('time', double(x.Time(:)), 'signals', struct('values', double(d), 'label', x.Name));
    else
        v = arrayfun(@conv, x, 'UniformOutput', false);
    end
elseif isa(x, 'Simulink.SimulationData.Dataset')
    v = struct();
    for k = 1:x.numElements
        el = x.getElement(k);
        nm = matlab.lang.makeValidName(char(el.Name));
        if isempty(el.Name), nm = sprintf('el%d', k); end
        if isfield(v, nm), nm = sprintf('%s_%d', nm, k); end
        if isprop(el, 'Values')
            v.(nm) = conv(el.Values);
        else
            v.(nm) = conv(el);
        end
    end
elseif isa(x, 'timetable')
    t = x.Properties.RowTimes;
    if isdatetime(t), t = t - t(1); end
    v = struct('time', seconds(t(:)));
    vars = x.Properties.VariableNames;
    for k = 1:numel(vars)
        c = x.(vars{k});
        if isnumeric(c) || islogical(c), v.(matlab.lang.makeValidName(vars{k})) = double(c); end
    end
elseif isstruct(x)
    v = x;
    f = fieldnames(x);
    for j = 1:numel(x)
        for k = 1:numel(f)
            v(j).(f{k}) = conv(x(j).(f{k}));
        end
    end
elseif iscell(x)
    v = cellfun(@conv, x, 'UniformOutput', false);
else
    v = x;
end
end
