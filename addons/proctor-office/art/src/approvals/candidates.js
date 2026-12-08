function candidateRows(s){try{const a=JSON.parse(s);return Array.isArray(a)?a.filter(x=>Array.isArray(x)&&typeof x[0]==='string'):[];}catch{return [];}}
